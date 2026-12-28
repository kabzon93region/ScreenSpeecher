from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from screenspeecher.upscale import (
    Plan, UpscaleError, UpscalePolicy, Upscaler, resolve_device,
)


@pytest.mark.parametrize(
    "mode,w,h,expected",
    [
        ("fast", 320, 180, (False, 1)),
        ("fast", 1280, 720, (False, 1)),
        ("quality", 320, 180, (True, 8)),
        ("quality", 640, 360, (True, 4)),
        ("quality", 1280, 720, (False, 2)),
        ("balanced", 320, 180, (True, 8)),
        ("balanced", 640, 360, (False, 2)),
        ("balanced", 800, 500, (False, 1)),
        ("balanced", 1280, 720, (False, 1)),
    ],
)
def test_policy_modes(mode: str, w: int, h: int, expected: tuple[bool, int]) -> None:
    plan = UpscalePolicy().plan(w, h, mode)
    assert (plan.use_sr, plan.scale) == expected
    assert plan.reason


@pytest.mark.parametrize("mode", ["quality", "balanced", "fast"])
@pytest.mark.parametrize("w,h", [(320, 180), (640, 360), (800, 500), (1280, 720)])
def test_policy_output_cap(mode: str, w: int, h: int) -> None:
    policy = UpscalePolicy(max_output_mp=4.0)
    plan = policy.plan(w, h, mode)
    out_w, out_h = plan.output_size(w, h)
    assert out_w * out_h <= 4_000_000


def test_policy_respects_custom_cap_and_thresholds() -> None:
    policy = UpscalePolicy(max_output_mp=0.1, balanced_sr_max_pixels=10_000,
                           balanced_lanczos_max_pixels=10_000)
    assert policy.plan(320, 180, "quality") == Plan(False, 1, "quality: original (output cap)")
    plan = policy.plan(100, 100, "balanced")
    assert plan.scale == 2
    assert not plan.use_sr


def test_policy_rejects_unknown_mode_and_bad_size() -> None:
    policy = UpscalePolicy()
    with pytest.raises(ValueError):
        policy.plan(100, 100, "ultra")
    with pytest.raises(ValueError):
        policy.plan(0, 100, "balanced")
    with pytest.raises(ValueError):
        UpscalePolicy(max_output_mp=0)


def test_fallback_plan_is_cheap_and_within_cap() -> None:
    policy = UpscalePolicy(max_output_mp=4.0)
    fallback = policy.fallback_plan(320, 180, "no model")
    assert fallback == Plan(False, 2, "no model; fallback Lanczos x2")
    huge = policy.fallback_plan(2000, 1500, "no model")
    assert huge.scale == 1
    assert "original" in huge.reason


@pytest.mark.parametrize(
    "preference,cuda,expected_device,reason_present",
    [
        ("auto", True, "cuda", False),
        ("auto", False, "cpu", False),
        ("cpu", True, "cpu", False),
        ("cuda", False, "cpu", True),
        ("cuda", True, "cuda", False),
    ],
)
def test_resolve_device(preference: str, cuda: bool, expected_device: str,
                        reason_present: bool) -> None:
    device, reason = resolve_device(preference, cuda_available=cuda)
    assert device == expected_device
    assert bool(reason) is reason_present


class FakeEnhancer:
    def __init__(self, device: str, path: Path, fail: bool = False) -> None:
        self.device = device
        self.path = path
        self.fail = fail
        self.calls = 0

    def enhance(self, bgr, outscale: int = 4):
        self.calls += 1
        if self.fail:
            raise RuntimeError("CUDA out of memory")
        height, width = bgr.shape[:2]
        return np.zeros((height * outscale, width * outscale, 3), dtype=np.uint8), None


def make_upscaler(tmp_path: Path, factory, **kwargs) -> Upscaler:
    weights = tmp_path / "weights.pth"
    weights.write_bytes(b"fake weights")
    kwargs.setdefault("cuda_available", False)
    return Upscaler(weights, enhancer_factory=factory, **kwargs)


def test_process_without_loaded_sr_falls_back_to_lanczos(tmp_path: Path) -> None:
    created = []

    def factory(device, path):
        enhancer = FakeEnhancer(device, path)
        created.append(enhancer)
        return enhancer

    upscaler = make_upscaler(tmp_path, factory)
    image = Image.new("RGB", (320, 180), "white")
    outcome = upscaler.process(image, "balanced")
    assert outcome.used_sr is False
    assert outcome.plan.scale == 2
    assert outcome.image.size == (640, 360)
    assert "не загружена" in (outcome.fallback_reason or "")
    assert created == []


def test_process_uses_sr_after_load_and_fast_avoids_it(tmp_path: Path) -> None:
    created = []

    def factory(device, path):
        enhancer = FakeEnhancer(device, path)
        created.append(enhancer)
        return enhancer

    upscaler = make_upscaler(tmp_path, factory)
    upscaler.load_model()
    assert upscaler.model_loaded
    assert upscaler.loaded_device == "cpu"
    assert len(created) == 1

    image = Image.new("RGB", (320, 180), "white")
    outcome = upscaler.process(image, "balanced")
    assert outcome.used_sr is True
    assert outcome.image.size == (2560, 1440)
    assert created[0].calls == 1

    fast = upscaler.process(image, "fast")
    assert fast.used_sr is False
    assert fast.image.size == (320, 180)
    assert created[0].calls == 1

    medium = Image.new("RGB", (640, 360), "white")
    medium_outcome = upscaler.process(medium, "balanced")
    assert medium_outcome.used_sr is False
    assert medium_outcome.image.size == (1280, 720)
    assert created[0].calls == 1


def test_sr_inference_failure_falls_back(tmp_path: Path) -> None:
    def factory(device, path):
        return FakeEnhancer(device, path, fail=True)

    upscaler = make_upscaler(tmp_path, factory)
    upscaler.load_model()
    image = Image.new("RGB", (320, 180), "white")
    outcome = upscaler.process(image, "quality")
    assert outcome.used_sr is False
    assert outcome.plan.scale == 2
    assert outcome.image.size == (640, 360)
    assert "RealESRGAN" in (outcome.fallback_reason or "")


def test_cuda_load_failure_falls_back_to_cpu(tmp_path: Path) -> None:
    created = []

    def factory(device, path):
        if device == "cuda":
            raise RuntimeError("CUDA model init failed")
        enhancer = FakeEnhancer(device, path)
        created.append(enhancer)
        return enhancer

    upscaler = make_upscaler(tmp_path, factory, cuda_available=True)
    upscaler.load_model()
    assert upscaler.loaded_device == "cpu"
    assert "CUDA" in (upscaler.device_fallback_reason or "")
    image = Image.new("RGB", (320, 180), "white")
    outcome = upscaler.process(image, "balanced")
    assert outcome.used_sr is True
    assert len(created) == 1


def test_load_failure_is_reported_and_process_still_returns(tmp_path: Path) -> None:
    def factory(device, path):
        raise RuntimeError("weights are corrupt")

    upscaler = make_upscaler(tmp_path, factory)
    with pytest.raises(UpscaleError):
        upscaler.load_model()
    assert upscaler.load_error is not None
    image = Image.new("RGB", (320, 180), "white")
    outcome = upscaler.process(image, "balanced")
    assert outcome.used_sr is False
    assert outcome.image.size == (640, 360)


def test_missing_weights_are_downloaded(tmp_path: Path) -> None:
    architecture_checks = []
    calls = []

    def downloader(url, dest, timeout=60, retries=3, **kwargs):
        calls.append((url, Path(dest), timeout, retries))
        Path(dest).write_bytes(b"downloaded weights")

    def factory(device, path):
        architecture_checks.append((device, Path(path)))
        return FakeEnhancer(device, path)

    weights = tmp_path / "missing.pth"
    upscaler = Upscaler(weights, enhancer_factory=factory, downloader=downloader,
                        cuda_available=False, download_timeout_s=7, download_retries=2)
    upscaler.load_model()
    assert len(calls) == 1
    assert calls[0][1] == weights
    assert calls[0][2] == 7
    assert calls[0][3] == 2
    assert weights.read_bytes() == b"downloaded weights"
    assert architecture_checks
