"""Adaptive image upscaling with optional RealESRGAN and CPU fallback."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

from PIL import Image, ImageEnhance, ImageFilter

from screenspeecher.download import download_file

logger = logging.getLogger(__name__)

SR_WEIGHTS_URL = (
    "https://github.com/xinntao/Real-ESRGAN/releases/download/"
    "v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth"
)
REALESRGAN_SCALE = 4
REALESRGAN_NUM_BLOCK = 6
REALESRGAN_NUM_FEAT = 64
REALESRGAN_NUM_GROW_CH = 32
REALESRGAN_CONTRAST_ENHANCE_FACTOR = 1.3
REALESRGAN_GAUSSIAN_BLUR_RADIUS = 0.6

EnhancerFactory = Callable[[str, Path], Any]
Downloader = Callable[..., None]


class UpscaleError(RuntimeError):
    """RealESRGAN weights could not be downloaded or the model did not load."""


@dataclass(frozen=True)
class Plan:
    use_sr: bool
    scale: int
    reason: str

    def output_size(self, width: int, height: int) -> Tuple[int, int]:
        return int(width) * self.scale, int(height) * self.scale


class UpscalePolicy:
    """Deterministic size-based plan; no model or image pixels required."""

    def __init__(
        self,
        max_output_mp: float = 4.0,
        balanced_sr_max_pixels: int = 90_000,
        balanced_lanczos_max_pixels: int = 250_000,
    ) -> None:
        if max_output_mp <= 0:
            raise ValueError("max_output_mp must be positive")
        self.max_output_mp = float(max_output_mp)
        self.balanced_sr_max_pixels = int(balanced_sr_max_pixels)
        self.balanced_lanczos_max_pixels = int(balanced_lanczos_max_pixels)

    def _fits(self, width: int, height: int, scale: int) -> bool:
        return width * height * scale * scale <= int(self.max_output_mp * 1_000_000)

    def plan(self, width: int, height: int, mode: str) -> Plan:
        if width <= 0 or height <= 0:
            raise ValueError("image dimensions must be positive")
        if mode not in {"quality", "balanced", "fast"}:
            raise ValueError(f"unknown upscale mode: {mode}")
        if mode == "fast":
            return Plan(False, 1, "fast: no upscaling")
        pixels = width * height
        if mode == "quality":
            if self._fits(width, height, 8):
                return Plan(True, 8, "quality: RealESRGAN x4 + Lanczos x2")
            if self._fits(width, height, 4):
                return Plan(True, 4, "quality: RealESRGAN x4 (output cap)")
            if self._fits(width, height, 2):
                return Plan(False, 2, "quality: Lanczos x2 (output cap)")
            return Plan(False, 1, "quality: original (output cap)")
        # balanced is the recommended default: use SR only for small areas.
        if pixels <= self.balanced_sr_max_pixels:
            if self._fits(width, height, 8):
                return Plan(True, 8, "balanced: small area, RealESRGAN x4 + Lanczos x2")
            if self._fits(width, height, 4):
                return Plan(True, 4, "balanced: small area, RealESRGAN x4 (output cap)")
        if pixels <= self.balanced_lanczos_max_pixels and self._fits(width, height, 2):
            return Plan(False, 2, "balanced: medium area, Lanczos x2")
        return Plan(False, 1, "balanced: original resolution")

    def fallback_plan(self, width: int, height: int, reason: str) -> Plan:
        """Cheap no-SR plan used when RealESRGAN is not available/fails."""
        if self._fits(width, height, 2):
            return Plan(False, 2, f"{reason}; fallback Lanczos x2")
        return Plan(False, 1, f"{reason}; fallback original")


@dataclass(frozen=True)
class UpscaleOutcome:
    image: Image.Image
    plan: Plan
    used_sr: bool
    fallback_reason: Optional[str]
    requested_mode: str


def resolve_device(
    preference: str, cuda_available: Optional[bool] = None,
) -> Tuple[str, Optional[str]]:
    """Resolve ``auto``/``cpu``/``cuda`` to a torch device name."""
    if preference not in {"auto", "cpu", "cuda"}:
        preference = "auto"
    if cuda_available is None:
        try:
            import torch

            cuda_available = bool(torch.cuda.is_available())
        except Exception as exc:  # noqa: BLE001 - torch absence is a fallback case
            return "cpu", f"torch недоступен: {exc}"
    if preference == "cpu":
        return "cpu", None
    if cuda_available:
        return "cuda", None
    if preference == "cuda":
        return "cpu", "CUDA недоступна, используется CPU"
    return "cpu", None


class Upscaler:
    """Loads RealESRGAN lazily and applies a :class:`~screenspeecher.upscale.Plan`.

    ``process`` never blocks waiting for a model load: if SR was never loaded
    or failed, it automatically falls back to Lanczos/original and records why
    in :class:`UpscaleOutcome`.  Inference errors on CUDA retry once on CPU.
    """

    def __init__(
        self,
        weights_path: Path,
        *,
        policy: Optional[UpscalePolicy] = None,
        device_preference: str = "auto",
        weights_url: str = SR_WEIGHTS_URL,
        download_timeout_s: float = 60.0,
        download_retries: int = 3,
        enhancer_factory: Optional[EnhancerFactory] = None,
        downloader: Optional[Downloader] = None,
        cuda_available: Optional[bool] = None,
    ) -> None:
        self.weights_path = Path(weights_path)
        self.policy = policy or UpscalePolicy()
        self._device_preference = device_preference
        self._weights_url = weights_url
        self._download_timeout_s = download_timeout_s
        self._download_retries = download_retries
        self._enhancer_factory = enhancer_factory
        self._downloader = downloader or download_file
        self._cuda_available = cuda_available
        self._state_lock = threading.RLock()
        self._load_lock = threading.Lock()
        self._enhancer: Any = None
        self.loaded_device: Optional[str] = None
        self.load_error: Optional[BaseException] = None
        self.device_fallback_reason: Optional[str] = None

    @property
    def model_loaded(self) -> bool:
        with self._state_lock:
            return self._enhancer is not None

    def _ensure_weights(self) -> None:
        if self.weights_path.is_file():
            return
        logger.info("Downloading RealESRGAN weights to %s", self.weights_path)
        self._downloader(
            self._weights_url, self.weights_path,
            timeout=self._download_timeout_s, retries=self._download_retries,
        )

    def _real_enhancer_factory(self, device_name: str, weights_path: Path) -> Any:
        import torch
        from basicsr.archs.rrdbnet_arch import RRDBNet
        from realesrgan import RealESRGANer

        model_arch = RRDBNet(
            num_in_ch=3, num_out_ch=3, num_feat=REALESRGAN_NUM_FEAT,
            num_block=REALESRGAN_NUM_BLOCK, num_grow_ch=REALESRGAN_NUM_GROW_CH,
            scale=REALESRGAN_SCALE,
        )
        return RealESRGANer(
            scale=REALESRGAN_SCALE,
            model_path=str(weights_path),
            model=model_arch,
            device=torch.device(device_name),
            half=False,
        )

    def _create_enhancer(self, device_name: str) -> Any:
        factory = self._enhancer_factory or self._real_enhancer_factory
        return factory(device_name, self.weights_path)

    def _load_on_device(self, device_name: str) -> None:
        self._ensure_weights()
        enhancer = self._create_enhancer(device_name)
        with self._state_lock:
            self._enhancer = enhancer
            self.loaded_device = device_name
            self.load_error = None

    def load_model(self) -> None:
        """Load (and download if missing) the SR model; raises UpscaleError."""
        with self._load_lock:
            if self.model_loaded:
                return
            device_name, reason = resolve_device(
                self._device_preference, self._cuda_available
            )
            if reason:
                logger.warning("RealESRGAN device: %s", reason)
                self.device_fallback_reason = reason
            try:
                self._load_on_device(device_name)
            except Exception as first_exc:  # noqa: BLE001 - convert to clear error
                logger.warning("RealESRGAN failed to load on %s: %s", device_name, first_exc)
                if device_name == "cuda":
                    try:
                        self._load_on_device("cpu")
                    except Exception as cpu_exc:  # noqa: BLE001
                        self.load_error = cpu_exc
                        raise UpscaleError(
                            f"RealESRGAN не загружен ни на CUDA, ни на CPU: {cpu_exc}"
                        ) from cpu_exc
                    self.device_fallback_reason = (
                        f"{reason + '; ' if reason else ''}"
                        f"CUDA load failed ({first_exc}); using CPU"
                    )
                else:
                    self.load_error = first_exc
                    raise UpscaleError(f"RealESRGAN не загружен: {first_exc}") from first_exc
            else:
                logger.info("RealESRGAN loaded on %s", self.loaded_device)

    def _enhance_with(self, image: Image.Image, enhancer: Any) -> Image.Image:
        import cv2
        import numpy as np

        rgb = np.asarray(image.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        sr_bgr, _ = enhancer.enhance(bgr, outscale=REALESRGAN_SCALE)
        sr_rgb = cv2.cvtColor(sr_bgr, cv2.COLOR_BGR2RGB)
        return Image.fromarray(sr_rgb)

    def _postprocess(self, image: Image.Image) -> Image.Image:
        image = ImageEnhance.Contrast(image).enhance(REALESRGAN_CONTRAST_ENHANCE_FACTOR)
        image = image.filter(ImageFilter.GaussianBlur(radius=REALESRGAN_GAUSSIAN_BLUR_RADIUS))
        return image

    def _apply_plan(self, image: Image.Image, plan: Plan, mode: str,
                    enhancer: Optional[Any], loaded_device: Optional[str]) -> Image.Image:
        width, height = image.size
        target = plan.output_size(width, height)
        if plan.use_sr:
            if enhancer is None:
                raise RuntimeError("RealESRGAN is not loaded")
            result = self._enhance_with(image, enhancer)
            if result.size != target:
                result = result.resize(target, Image.Resampling.LANCZOS)
        else:
            if target == image.size:
                result = image.convert("RGB")
            else:
                result = image.convert("RGB").resize(target, Image.Resampling.LANCZOS)
        if mode == "quality":
            result = self._postprocess(result)
        return result

    def process(self, image: Image.Image, mode: str = "balanced") -> UpscaleOutcome:
        width, height = image.size
        plan = self.policy.plan(width, height, mode)
        if not plan.use_sr:
            result = self._apply_plan(image, plan, mode, None, None)
            return UpscaleOutcome(result, plan, False, None, mode)

        with self._state_lock:
            enhancer = self._enhancer
            loaded_device = self.loaded_device
        if enhancer is None:
            fallback = self.policy.fallback_plan(
                width, height, "RealESRGAN не загружена"
            )
            result = self._apply_plan(image, fallback, mode, None, None)
            return UpscaleOutcome(result, fallback, False, fallback.reason, mode)

        try:
            result = self._apply_plan(image, plan, mode, enhancer, loaded_device)
            return UpscaleOutcome(result, plan, True, None, mode)
        except Exception as exc:  # noqa: BLE001 - fall back to CPU or Lanczos
            logger.warning("RealESRGAN inference failed on %s: %s",
                           loaded_device, exc)
            if loaded_device == "cuda":
                try:
                    with self._load_lock:
                        self._load_on_device("cpu")
                    with self._state_lock:
                        cpu_enhancer = self._enhancer
                    result = self._apply_plan(image, plan, mode, cpu_enhancer, "cpu")
                    self.device_fallback_reason = (
                        f"CUDA inference failed ({exc}); using CPU"
                    )
                    return UpscaleOutcome(
                        result, plan, True, self.device_fallback_reason, mode
                    )
                except Exception as cpu_exc:  # noqa: BLE001
                    logger.error("RealESRGAN CPU fallback failed: %s", cpu_exc)
                    exc = cpu_exc
                    # fall through to no-SR fallback
                    with self._state_lock:
                        self.load_error = cpu_exc
            fallback = self.policy.fallback_plan(
                width, height, f"RealESRGAN недоступен: {exc}"
            )
            result = self._apply_plan(image, fallback, mode, None, None)
            return UpscaleOutcome(result, fallback, False, fallback.reason, mode)


__all__ = [
    "Plan", "UpscaleError", "UpscaleOutcome", "UpscalePolicy", "Upscaler",
    "resolve_device", "SR_WEIGHTS_URL",
]
