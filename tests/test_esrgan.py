from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import torch

from screenspeecher.esrgan import RRDBNet, RealESRGANUpsampler


def _tiny_model() -> RRDBNet:
    return RRDBNet(
        num_in_ch=3, num_out_ch=3, scale=4,
        num_feat=8, num_block=1, num_grow_ch=4,
    ).eval()


def test_rrdbnet_scales_input_by_four() -> None:
    model = _tiny_model()
    with torch.no_grad():
        output = model(torch.zeros(1, 3, 8, 8))
    assert output.shape == (1, 3, 32, 32)


def test_rrdbnet_rejects_unsupported_scale() -> None:
    with pytest.raises(ValueError):
        RRDBNet(scale=2)


def test_upsampler_loads_params_ema_and_enhances(tmp_path: Path) -> None:
    reference = _tiny_model()
    checkpoint_path = tmp_path / "tiny.pth"
    torch.save({"params_ema": reference.state_dict()}, checkpoint_path)
    upsampler = RealESRGANUpsampler(
        scale=4,
        model_path=str(checkpoint_path),
        model=_tiny_model(),
        device=torch.device("cpu"),
        half=False,
        pre_pad=2,
    )
    image = np.zeros((16, 16, 3), dtype=np.uint8)
    output, mode = upsampler.enhance(image, outscale=4)
    assert output.shape == (64, 64, 3)
    assert output.dtype == np.uint8
    assert mode == "RGB"
