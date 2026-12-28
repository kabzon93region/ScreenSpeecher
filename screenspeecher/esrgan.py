"""Small, dependency-light RealESRGAN x4 inference helper.

The project used to depend on ``realesrgan==0.3.0`` and ``basicsr==1.4.2``.
Those packages are no longer maintained and BasicSR imports a removed
``torchvision.transforms.functional_tensor`` module on modern torchvision.
This module keeps only the code needed for the anime 6B x4 model:

* the RRDBNet architecture (state-dict names match the upstream weights);
* loading the ``params_ema`` checkpoint;
* the same reflect pre-padding, cropping and BGR conversion as the original
  ``RealESRGANer.enhance`` (without tiling, which this app never enabled).

The RRDBNet architecture is adapted from the BSD-3-Clause Real-ESRGAN
project (https://github.com/xinntao/Real-ESRGAN). Its license text is next to
this file in ``ESRGAN_LICENSE.txt``.
"""
from __future__ import annotations

from typing import Any, Optional, Tuple

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

SCALE = 4
PRE_PAD = 10


class _ResidualDenseBlock(nn.Module):
    def __init__(self, num_feat: int = 64, num_grow_ch: int = 32) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(num_feat, num_grow_ch, 3, 1, 1)
        self.conv2 = nn.Conv2d(num_feat + num_grow_ch, num_grow_ch, 3, 1, 1)
        self.conv3 = nn.Conv2d(num_feat + 2 * num_grow_ch, num_grow_ch, 3, 1, 1)
        self.conv4 = nn.Conv2d(num_feat + 3 * num_grow_ch, num_grow_ch, 3, 1, 1)
        self.conv5 = nn.Conv2d(num_feat + 4 * num_grow_ch, num_feat, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x1 = self.lrelu(self.conv1(x))
        x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
        return x5 * 0.2 + x


class _RRDB(nn.Module):
    def __init__(self, num_feat: int, num_grow_ch: int = 32) -> None:
        super().__init__()
        self.rdb1 = _ResidualDenseBlock(num_feat, num_grow_ch)
        self.rdb2 = _ResidualDenseBlock(num_feat, num_grow_ch)
        self.rdb3 = _ResidualDenseBlock(num_feat, num_grow_ch)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.rdb1(x)
        out = self.rdb2(out)
        out = self.rdb3(out)
        return out * 0.2 + x


class RRDBNet(nn.Module):
    """RRDBNet for the x4 RealESRGAN anime 6B weights.

    The parameter names and forward pass follow the upstream architecture so
    existing ``params_ema`` checkpoints load with ``strict=True``.
    """

    def __init__(
        self,
        num_in_ch: int = 3,
        num_out_ch: int = 3,
        scale: int = SCALE,
        num_feat: int = 64,
        num_block: int = 6,
        num_grow_ch: int = 32,
    ) -> None:
        super().__init__()
        if scale != SCALE:
            raise ValueError(f"only scale {SCALE} is supported, got {scale}")
        self.scale = scale
        self.conv_first = nn.Conv2d(num_in_ch, num_feat, 3, 1, 1)
        self.body = nn.Sequential(
            *[_RRDB(num_feat, num_grow_ch) for _ in range(num_block)]
        )
        self.conv_body = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
        self.conv_hr = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
        self.conv_last = nn.Conv2d(num_feat, num_out_ch, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        feat = self.conv_first(x)
        body_feat = self.conv_body(self.body(feat))
        feat = feat + body_feat
        feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
        feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
        return self.conv_last(self.lrelu(self.conv_hr(feat)))


class RealESRGANUpsampler:
    """x4 RealESRGAN inference compatible with the old ``enhancer.enhance`` API."""

    def __init__(
        self,
        *,
        scale: int,
        model_path: str,
        model: nn.Module,
        device: Optional[torch.device] = None,
        half: bool = False,
        pre_pad: int = PRE_PAD,
    ) -> None:
        if scale != SCALE:
            raise ValueError(f"only scale {SCALE} is supported, got {scale}")
        self.scale = scale
        self.pre_pad = int(pre_pad)
        self.half = bool(half)
        self.device = device or torch.device(
            "cuda" if torch.cuda.is_available() else "cpu"
        )
        checkpoint = torch.load(model_path, map_location="cpu", weights_only=True)
        key = "params_ema" if "params_ema" in checkpoint else "params"
        model.load_state_dict(checkpoint[key], strict=True)
        model.eval()
        self.model = model.to(self.device)
        if self.half:
            self.model = self.model.half()

    @torch.no_grad()
    def enhance(
        self, img: np.ndarray, outscale: Optional[float] = None
    ) -> Tuple[np.ndarray, str]:
        """Upscale a BGR uint8 image; returns ``(BGR uint8, "RGB")``."""
        if img.ndim != 3 or img.shape[2] != 3:
            raise ValueError("expected an HxWx3 BGR image")
        height, width = img.shape[:2]
        rgb = np.asarray(img, dtype=np.float32)[:, :, ::-1] / 255.0
        tensor = torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1)))
        tensor = tensor.unsqueeze(0).to(self.device)
        if self.half:
            tensor = tensor.half()
        if self.pre_pad:
            tensor = F.pad(tensor, (0, self.pre_pad, 0, self.pre_pad), "reflect")
        output = self.model(tensor)
        output = output[:, :, : height * self.scale, : width * self.scale]
        array = output.squeeze(0).float().cpu().clamp_(0, 1).numpy()
        array = np.transpose(array, (1, 2, 0))[:, :, ::-1]
        result = np.round(array * 255.0).astype(np.uint8)
        if outscale is not None and float(outscale) != float(self.scale):
            import cv2

            result = cv2.resize(
                result,
                (int(width * outscale), int(height * outscale)),
                interpolation=cv2.INTER_LANCZOS4,
            )
        return result, "RGB"


__all__ = ["RRDBNet", "RealESRGANUpsampler"]
