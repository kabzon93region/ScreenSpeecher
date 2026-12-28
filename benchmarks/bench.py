"""Reproducible benchmark for ScreenSpeecher.

Run all sections (each runs in its own process)::

    python benchmarks/bench.py --json benchmarks/results/baseline.json

Use ``--sections text,ocr`` for a quick subset. Every section logs progress to
the console and to timestamped files outside the repository (under %TEMP%).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib
import importlib.metadata
import json
import logging
import math
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import psutil

BENCH_DIR = Path(__file__).resolve().parent
ROOT = BENCH_DIR.parent
FIXTURES = BENCH_DIR / "fixtures"
RESULTS_DIR = BENCH_DIR / "results"
SECTION_NAMES = ("import", "text", "ocr", "tts", "sr", "startup")
DEFAULT_TIMEOUTS = {"import": 180, "text": 3600, "ocr": 600, "tts": 3600, "sr": 3600, "startup": 300}
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LOGGER_NAME = "screenspeecher.bench"


def _now_stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def _temp_dir() -> Path:
    path = Path(os.environ.get("TEMP") or tempfile.gettempdir()) / "ScreenSpeecher-bench"
    path.mkdir(parents=True, exist_ok=True)
    return path


def configure_logging(name: str, log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False
    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)-8s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(console)
    logger.addHandler(file_handler)
    return logger


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _mb(value: float) -> float:
    return round(value / (1024.0 * 1024.0), 2)


def _stats(values: Sequence[float]) -> Dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)
    rank = max(1, math.ceil(0.95 * len(ordered)))
    return {
        "count": len(values),
        "min_s": round(ordered[0], 4),
        "median_s": round(ordered[len(ordered) // 2] if len(ordered) % 2 else
                           (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2, 4),
        "p95_s": round(ordered[rank - 1], 4),
        "max_s": round(ordered[-1], 4),
    }


def _read_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _section_import() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import ScreenSpeecher  # noqa: F401
    import_s = time.perf_counter() - t0
    textproc_import_s: Optional[float] = None
    if (ROOT / "screenspeecher" / "textproc.py").is_file():
        t0 = time.perf_counter()
        importlib.import_module("screenspeecher.textproc")
        textproc_import_s = time.perf_counter() - t0
    import torch
    import easyocr
    return {
        "import_screen_speecher_s": round(import_s, 4),
        "textproc_import_s": None if textproc_import_s is None else round(textproc_import_s, 4),
        "torch_version": torch.__version__,
        "torch_cuda_available": bool(torch.cuda.is_available()),
        "torch_cuda_version": torch.version.cuda,
        "easyocr_version": easyocr.__version__,
        "textproc_module_present": (ROOT / "screenspeecher" / "textproc.py").is_file(),
    }


def _legacy_text_pipeline() -> Tuple[Callable[[str], str], Callable[[str], str], float, str]:
    t0 = time.perf_counter()
    import ScreenSpeecher as ss
    init_s = time.perf_counter() - t0
    correct = ss.correct_text_via_dict
    process = lambda text: ss.ScreenCaptureApp.process_text(None, text)
    return correct, process, init_s, "legacy-monolith"


def _current_text_pipeline() -> Tuple[Callable[[str], str], Callable[[str], str], float, str]:
    t0 = time.perf_counter()
    import screenspeecher.textproc as tp
    from screenspeecher.stresser import load_ruaccent_stresser
    processor = tp.create_text_processor(ROOT / "russian-dict.txt", load_ruaccent_stresser)
    init_s = time.perf_counter() - t0
    correct = processor.correct_text
    process = processor.process_text
    return correct, process, init_s, "screenspeecher.textproc"


def _section_text(text_repeats: Optional[int], text_sizes: Sequence[int]) -> Dict[str, Any]:
    if (ROOT / "screenspeecher" / "textproc.py").is_file():
        correct, process, init_s, implementation = _current_text_pipeline()
    else:
        correct, process, init_s, implementation = _legacy_text_pipeline()
    default_repeats = {100: 3, 500: 3, 1000: 1}
    results: Dict[str, Any] = {"implementation": implementation,
                               "processor_init_s": round(init_s, 4),
                               "fixtures": {}}
    hashes: Dict[str, str] = {}
    for word_count in text_sizes:
        text = _read_text(f"text_{word_count}.txt")
        repeats = text_repeats or default_repeats[word_count]
        dict_times: List[float] = []
        process_times: List[float] = []
        total_times: List[float] = []
        corrected = ""
        processed = ""
        for _ in range(repeats):
            t0 = time.perf_counter()
            corrected = correct(text)
            t1 = time.perf_counter()
            processed = process(corrected)
            t2 = time.perf_counter()
            dict_times.append(t1 - t0)
            process_times.append(t2 - t1)
            total_times.append(t2 - t0)
        hashes[str(word_count)] = hashlib.sha256(processed.encode("utf-8")).hexdigest()
        results["fixtures"][str(word_count)] = {
            "runs": repeats,
            "dict_correct": _stats(dict_times),
            "process": _stats(process_times),
            "total": _stats(total_times),
        }
    results["output_sha256"] = hashes
    control_outputs: Dict[str, Any] = {}
    for index in (1, 2, 3):
        text = _read_text(f"control_{index}.txt")
        corrected = correct(text)
        processed = process(corrected)
        control_outputs[str(index)] = {"corrected": corrected, "processed": processed}
    results["control_outputs"] = control_outputs
    return results


def _section_ocr() -> Dict[str, Any]:
    import numpy as np
    from PIL import Image

    image_path = FIXTURES / "ocr_1000x260.png"
    image = np.array(Image.open(image_path).convert("RGB"))
    if (ROOT / "screenspeecher" / "ocr.py").is_file():
        from screenspeecher.config import Settings
        from screenspeecher.ocr import load_reader, recognize
        import easyocr  # noqa: F401 - import before timing reader creation

        settings = Settings(
            project_root=ROOT,
            dict_path=ROOT / "russian-dict.txt",
            tts_model_path=ROOT / "model.pt",
            sr_weights_path=ROOT / "RealESRGAN_x4plus_anime_6B.pth",
            worked_dir=ROOT / "Worked",
            temp_dir=ROOT / "tmp",
        )
        t0 = time.perf_counter()
        reader = load_reader(settings)
        reader_init_s = time.perf_counter() - t0
        bgr = image[:, :, ::-1].copy()
        t0 = time.perf_counter()
        first_result = recognize(reader, bgr)
        first_read_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        second_result = recognize(reader, bgr)
        second_read_s = time.perf_counter() - t0
        recognized = second_result.text
        first_recognized = first_result.text
        lines = second_result.lines
        average_confidence = (
            sum(line.confidence for line in lines) / len(lines) if lines else 0.0
        )
        implementation = "screenspeecher.ocr"
    else:
        import easyocr

        t0 = time.perf_counter()
        reader = easyocr.Reader(["ru", "en"], detector="dbnet", recognizer="standard")
        reader_init_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        first = reader.readtext(image)
        first_read_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        second = reader.readtext(image)
        second_read_s = time.perf_counter() - t0
        recognized = " ".join(item[1] for item in second)
        first_recognized = " ".join(item[1] for item in first)
        average_confidence = (
            sum(float(item[2]) for item in second) / len(second) if second else 0.0
        )
        implementation = "legacy-easyocr"
    return {
        "image": "ocr_1000x260.png",
        "implementation": implementation,
        "reader_init_s": round(reader_init_s, 4),
        "first_read_s": round(first_read_s, 4),
        "warm_read_s": round(second_read_s, 4),
        "recognized_text": recognized,
        "average_confidence": round(average_confidence, 4),
        "first_recognized_text": first_recognized,
    }


def _section_tts() -> Dict[str, Any]:
    import torch
    model_path = ROOT / "model.pt"
    short_text = _read_text("tts_short.txt")
    long_text = _read_text("tts_long.txt")
    t0 = time.perf_counter()
    model = torch.package.PackageImporter(str(model_path)).load_pickle("tts_models", "model")
    model.to("cpu")
    load_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    first_audio = model.apply_tts(text=short_text, speaker="kseniya", sample_rate=48000)
    short_first_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    short_audio = model.apply_tts(text=short_text, speaker="kseniya", sample_rate=48000)
    short_warm_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    long_audio = model.apply_tts(text=long_text, speaker="kseniya", sample_rate=48000)
    long_s = time.perf_counter() - t0

    def duration_s(audio: Any) -> float:
        try:
            return float(audio.size(-1)) / 48000.0
        except Exception:  # noqa: BLE001 - benchmark diagnostics only
            return float(len(audio)) / 48000.0

    result: Dict[str, Any] = {
        "model_load_s": round(load_s, 4),
        "short_first_s": round(short_first_s, 4),
        "short_warm_s": round(short_warm_s, 4),
        "long_s": round(long_s, 4),
        "short_audio_s": round(duration_s(short_audio), 4),
        "long_audio_s": round(duration_s(long_audio), 4),
        "short_chars": len(short_text.strip()),
        "long_chars": len(long_text.strip()),
        "sample_rate": 48000,
        "speaker": "kseniya",
    }
    if (ROOT / "screenspeecher" / "tts.py").is_file():
        from screenspeecher.tts import TtsModel, TtsPipeline

        class _BenchAudio:
            is_playing = False
            is_paused = False

            def play(self, path: Any) -> None:
                return None

            def stop(self) -> bool:
                return True

            def consume_error(self) -> None:
                return None

        long_1000 = _read_text("tts_1000.txt").strip()
        model_wrapper = TtsModel(model, sample_rate=48000, speaker="kseniya")
        pipeline = TtsPipeline(
            model_wrapper, _BenchAudio(), chunk_chars=350, max_chars=6000,
            sample_rate=48000,
        )
        with tempfile.TemporaryDirectory(prefix="ss-bench-tts-") as tmp:
            t0 = time.perf_counter()
            run = pipeline.run(long_1000, Path(tmp), Path(tmp) / "audio.wav")
            pipeline_total_s = time.perf_counter() - t0
        first_sound = run.first_audio_s if run.first_audio_s is not None else pipeline_total_s
        result.update({
            "pipeline_chars": len(long_1000),
            "pipeline_chunks": len(run.chunk_texts),
            "pipeline_first_audio_s": round(first_sound, 4),
            "pipeline_total_s": round(pipeline_total_s, 4),
            "time_to_first_sound_s": round(first_sound, 4),
            "time_to_first_sound_note": (
                "screenspeecher.tts pipeline: first 350-char chunk is played "
                "immediately; next chunks are synthesized while the previous plays"
            ),
            "implementation": "screenspeecher.tts",
        })
    else:
        result.update({
            "time_to_first_sound_s": round(long_s, 4),
            "time_to_first_sound_note": (
                "baseline: the whole long text is synthesized before playback"
            ),
            "implementation": "legacy-direct",
        })
    return result


def _section_sr() -> Dict[str, Any]:
    from PIL import Image

    if (ROOT / "screenspeecher" / "upscale.py").is_file():
        from screenspeecher.config import Settings
        from screenspeecher.upscale import UpscalePolicy, Upscaler

        settings = Settings(
            project_root=ROOT,
            dict_path=ROOT / "russian-dict.txt",
            tts_model_path=ROOT / "model.pt",
            sr_weights_path=ROOT / "RealESRGAN_x4plus_anime_6B.pth",
            worked_dir=ROOT / "Worked",
            temp_dir=ROOT / "tmp",
        )
        policy = UpscalePolicy(
            max_output_mp=settings.upscale_max_output_mp,
            balanced_sr_max_pixels=settings.balanced_sr_max_pixels,
            balanced_lanczos_max_pixels=settings.balanced_lanczos_max_pixels,
        )
        upscaler = Upscaler(
            ROOT / "RealESRGAN_x4plus_anime_6B.pth",
            policy=policy,
            device_preference=settings.device,
            download_timeout_s=settings.download_timeout_s,
            download_retries=settings.download_retries,
        )
        t0 = time.perf_counter()
        upscaler.load_model()
        model_load_s = time.perf_counter() - t0
        warmup_image = Image.new("RGB", (64, 48), "white")
        t0 = time.perf_counter()
        upscaler.process(warmup_image, "balanced")
        warmup_s = time.perf_counter() - t0
        output: Dict[str, Any] = {
            "implementation": "screenspeecher.upscale",
            "mode": "adaptive_modes",
            "model_load_s": round(model_load_s, 4),
            "model_warmup_s": round(warmup_s, 4),
            "balanced_sr_max_pixels": policy.balanced_sr_max_pixels,
            "balanced_lanczos_max_pixels": policy.balanced_lanczos_max_pixels,
            "max_output_mp": policy.max_output_mp,
            "modes": {},
        }
        for mode in ("balanced", "quality", "fast"):
            rows: List[Dict[str, Any]] = []
            for width, height in ((320, 180), (640, 360), (1280, 720)):
                path = FIXTURES / f"sr_{width}x{height}.png"
                image = Image.open(path).convert("RGB")
                t0 = time.perf_counter()
                outcome = upscaler.process(image, mode)
                elapsed = time.perf_counter() - t0
                rows.append({
                    "input": [width, height],
                    "output": list(outcome.image.size),
                    "seconds": round(elapsed, 4),
                    "used_sr": outcome.used_sr,
                    "scale": outcome.plan.scale,
                    "plan": outcome.plan.reason,
                    "fallback_reason": outcome.fallback_reason,
                })
                del image, outcome
            output["modes"][mode] = rows
        return output

    t0 = time.perf_counter()
    import ScreenSpeecher as ss
    import_s = time.perf_counter() - t0
    warmup = Image.new("RGB", (64, 48), "white")
    t0 = time.perf_counter()
    ss.preprocess_universal(warmup)
    warmup_s = time.perf_counter() - t0
    sizes: List[Dict[str, Any]] = []
    for width, height in ((320, 180), (640, 360), (1280, 720)):
        path = FIXTURES / f"sr_{width}x{height}.png"
        image = Image.open(path).convert("RGB")
        t0 = time.perf_counter()
        result = ss.preprocess_universal(image)
        elapsed = time.perf_counter() - t0
        sizes.append({
            "input": [width, height],
            "output": list(result.size),
            "seconds": round(elapsed, 4),
        })
        del image, result
    return {
        "mode": "legacy_quality_x8",
        "implementation": "legacy-monolith",
        "import_s": round(import_s, 4),
        "model_warmup_s": round(warmup_s, 4),
        "sizes": sizes,
    }


def _section_startup() -> Dict[str, Any]:
    import psutil
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    command = [sys.executable, "-X", "utf8", str(ROOT / "ScreenSpeecher.py")]
    started = time.perf_counter()
    app = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    lines: "queue.Queue[Optional[str]]" = queue.Queue()

    def reader() -> None:
        assert app.stdout is not None
        try:
            for raw in iter(app.stdout.readline, ""):
                lines.put(raw.rstrip("\r\n"))
        finally:
            lines.put(None)

    thread = threading.Thread(target=reader, name="startup-reader", daemon=True)
    thread.start()
    ready_s: Optional[float] = None
    ready_line = ""
    collected: List[str] = []
    app_psutil = psutil.Process(app.pid)
    deadline = started + 240.0
    next_heartbeat = started + 30.0
    try:
        while time.perf_counter() < deadline:
            remaining = max(0.2, min(1.0, deadline - time.perf_counter()))
            try:
                line = lines.get(timeout=remaining)
            except queue.Empty:
                line = "__TIMEOUT_TICK__"
            if line is None:
                break
            if line != "__TIMEOUT_TICK__":
                clean = ANSI_RE.sub("", line).strip()
                if clean:
                    collected.append(clean)
                    logging.getLogger(LOGGER_NAME).info("app: %s", clean)
                if "Программа готова" in clean:
                    ready_s = time.perf_counter() - started
                    ready_line = clean
                    break
            now = time.perf_counter()
            if now >= next_heartbeat:
                logging.getLogger(LOGGER_NAME).info(
                    "waiting for app startup: elapsed %.0fs, timeout in %.0fs",
                    now - started, max(0.0, deadline - now),
                )
                next_heartbeat = now + 30.0
        if ready_s is None and app.poll() is not None and lines.empty():
            ready_s = None
    finally:
        # The venv python.exe is a small launcher that starts the real
        # interpreter as a child.  Measure the whole tree and report the
        # largest peak so the result is not the launcher's few megabytes.
        descendants = []
        try:
            descendants = app_psutil.children(recursive=True)
        except psutil.Error as exc:
            logging.getLogger(LOGGER_NAME).warning(
                "cannot list app children: %s", exc
            )
        peak_wset_mb = None
        for proc in [app_psutil] + descendants:
            try:
                info = proc.memory_info()
                value = _mb(getattr(info, "peak_wset", info.rss))
            except psutil.Error:
                continue
            if peak_wset_mb is None or value > peak_wset_mb:
                peak_wset_mb = value
        terminated_ok = False
        try:
            app.terminate()
            app.wait(timeout=5)
            terminated_ok = True
        except Exception:  # noqa: BLE001 - cleanup must not hide benchmark result
            try:
                app_psutil.kill()
            except psutil.Error:
                pass
            try:
                app.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        try:
            for child in descendants:
                try:
                    child.kill()
                except psutil.Error:
                    pass
            psutil.wait_procs(descendants, timeout=2)
        except psutil.Error as exc:
            logging.getLogger(LOGGER_NAME).warning(
                "cannot clean up app children: %s", exc
            )
        thread.join(timeout=2)
    if ready_s is None:
        tail = " | ".join(collected[-8:])
        raise RuntimeError(f"application did not reach ready marker within 240s; output tail: {tail}")
    return {
        "ready_s": round(ready_s, 4),
        "ready_line": ready_line,
        "app_peak_wset_mb": peak_wset_mb,
        "terminated_cleanly": terminated_ok,
        "command": "python ScreenSpeecher.py",
    }


class _MemoryTracker:
    def __init__(self) -> None:
        self.process = psutil.Process()
        self.stop = threading.Event()
        self.peak_rss = 0
        self.peak_wset = 0
        initial = self._read()
        self.peak_rss = initial[0]
        self.peak_wset = initial[1]
        self.thread = threading.Thread(target=self._run, name="memory-monitor", daemon=True)

    def _read(self) -> Tuple[int, int]:
        try:
            info = self.process.memory_info()
            rss = int(getattr(info, "rss", 0))
            wset = int(getattr(info, "peak_wset", rss))
            return rss, wset
        except psutil.Error:
            return 0, 0

    def _run(self) -> None:
        while not self.stop.wait(0.2):
            rss, wset = self._read()
            self.peak_rss = max(self.peak_rss, rss)
            self.peak_wset = max(self.peak_wset, wset)

    def start(self) -> None:
        self.thread.start()

    def finish(self) -> Tuple[float, float]:
        self.stop.set()
        self.thread.join(timeout=2)
        rss, wset = self._read()
        self.peak_rss = max(self.peak_rss, rss)
        self.peak_wset = max(self.peak_wset, wset)
        return _mb(self.peak_rss), _mb(self.peak_wset)


class _Heartbeat:
    def __init__(self, section: str) -> None:
        self.section = section
        self.stop = threading.Event()
        self.started = time.perf_counter()
        self.thread = threading.Thread(target=self._run, name="heartbeat", daemon=True)
        self.logger = logging.getLogger(LOGGER_NAME)

    def _run(self) -> None:
        while not self.stop.wait(15.0):
            self.logger.info("still running: section=%s elapsed=%.0fs", self.section,
                             time.perf_counter() - self.started)

    def start(self) -> None:
        self.thread.start()

    def finish(self) -> None:
        self.stop.set()
        self.thread.join(timeout=2)


def _worker_main(args: argparse.Namespace) -> int:
    result_path = (args.result_json or
                   (_temp_dir() / f"bench-worker-{args.worker}-{_now_stamp()}.json")).resolve()
    log_path = (args.worker_log or
                (_temp_dir() / f"bench-worker-{args.worker}-{_now_stamp()}.log")).resolve()
    logger = configure_logging(LOGGER_NAME, log_path)
    logger.info("START worker bench.py section=%s cwd=%s python=%s log=%s",
                args.worker, Path.cwd(), sys.executable, log_path)
    memory = _MemoryTracker()
    memory.start()
    heartbeat = _Heartbeat(args.worker)
    heartbeat.start()
    started = time.perf_counter()
    payload: Dict[str, Any] = {"section": args.worker, "status": "running"}
    exit_code = 0
    try:
        logger.info("== stage 1/1: section %s ==", args.worker)
        if args.worker == "import":
            payload.update(_section_import())
        elif args.worker == "text":
            payload.update(_section_text(args.text_repeats, args.text_sizes))
        elif args.worker == "ocr":
            payload.update(_section_ocr())
        elif args.worker == "tts":
            payload.update(_section_tts())
        elif args.worker == "sr":
            payload.update(_section_sr())
        elif args.worker == "startup":
            payload.update(_section_startup())
        else:  # pragma: no cover - argparse validates choices
            raise ValueError(f"unknown section {args.worker}")
        payload["status"] = "ok"
    except Exception as exc:  # noqa: BLE001 - benchmark must report any failure
        exit_code = 1
        payload["status"] = "error"
        payload["error"] = f"{type(exc).__name__}: {exc}"
        payload["traceback"] = traceback.format_exc()
        logger.exception("section %s failed", args.worker)
    finally:
        heartbeat.finish()
        peak_rss_mb, peak_wset_mb = memory.finish()
        elapsed = time.perf_counter() - started
        payload["elapsed_s"] = round(elapsed, 4)
        payload["peak_rss_mb"] = peak_rss_mb
        payload["peak_wset_mb"] = peak_wset_mb
        payload["worker_log"] = str(log_path)
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        logger.info("RESULT: %s section=%s elapsed=%.2fs log=%s",
                    payload["status"], args.worker, elapsed, log_path)
    return exit_code


def _kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try:
                child.kill()
            except psutil.Error:
                pass
        parent.kill()
    except psutil.Error:
        pass


def _run_worker(section: str, args: argparse.Namespace, timeout: int,
                logger: logging.Logger, parent_log: Path) -> Dict[str, Any]:
    stamp = _now_stamp()
    result_path = _temp_dir() / f"bench-result-{section}-{stamp}.json"
    worker_log = _temp_dir() / f"bench-worker-{section}-{stamp}.log"
    command = [
        sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--worker", section,
        "--result-json", str(result_path), "--worker-log", str(worker_log),
    ]
    if args.text_repeats is not None:
        command += ["--text-repeats", str(args.text_repeats)]
    if args.text_sizes != [100, 500, 1000]:
        command += ["--text-sizes", ",".join(str(size) for size in args.text_sizes)]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    logger.info("START section=%s timeout=%ss worker_log=%s", section, timeout, worker_log)
    logger.info("command: %s", " ".join(command))
    started = time.perf_counter()
    proc = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", bufsize=1)
    lines: "queue.Queue[Optional[str]]" = queue.Queue()

    def reader() -> None:
        assert proc.stdout is not None
        try:
            for raw in iter(proc.stdout.readline, ""):
                lines.put(raw.rstrip("\r\n"))
        finally:
            lines.put(None)

    thread = threading.Thread(target=reader, name=f"reader-{section}", daemon=True)
    thread.start()
    timed_out = False
    next_heartbeat = started + 30.0
    try:
        while True:
            elapsed = time.perf_counter() - started
            if elapsed > timeout:
                timed_out = True
                logger.error("TIMEOUT section=%s after %.0fs; killing worker tree", section, timeout)
                _kill_tree(proc.pid)
                break
            try:
                line = lines.get(timeout=1.0)
            except queue.Empty:
                line = "__TICK__"
            if line is None:
                break
            if line != "__TICK__":
                logger.info("worker[%s] %s", section, line)
            now = time.perf_counter()
            if now >= next_heartbeat:
                logger.info("still running: section=%s elapsed=%.0fs remaining=%ss",
                            section, now - started, max(0, int(timeout - (now - started))))
                next_heartbeat = now + 30.0
        try:
            return_code = proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            timed_out = True
            logger.error("worker section=%s did not exit after output closed; killing", section)
            _kill_tree(proc.pid)
            return_code = proc.wait(timeout=10)
    finally:
        thread.join(timeout=3)
        if proc.stdout is not None:
            proc.stdout.close()

    elapsed = time.perf_counter() - started
    result: Dict[str, Any] = {"status": "error", "section": section,
                              "worker_log": str(worker_log), "elapsed_s": round(elapsed, 4),
                              "returncode": return_code}
    if result_path.is_file():
        try:
            worker_payload = json.loads(result_path.read_text(encoding="utf-8"))
            worker_payload.pop("section", None)
            result.update(worker_payload)
        except Exception as exc:  # noqa: BLE001 - report malformed worker JSON
            logger.error("cannot read worker result for %s: %s", section, exc)
            result["error"] = f"cannot read worker result: {exc}"
    else:
        result["error"] = "worker produced no result JSON"
    if timed_out:
        result["status"] = "error"
        result["error"] = f"timeout after {timeout}s"
    elif return_code != 0 and result.get("status") == "ok":
        result["status"] = "error"
        result["error"] = f"worker exited with code {return_code}"
    result["elapsed_wall_s"] = round(elapsed, 4)
    result["text_repeats"] = args.text_repeats
    logger.info("RESULT section=%s status=%s elapsed=%.2fs log=%s", section,
                result.get("status"), elapsed, worker_log)
    return result


def _package_version(name: str) -> Optional[str]:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None
    except Exception:  # noqa: BLE001 - metadata is diagnostic only
        return None


def _collect_meta(args: argparse.Namespace, sections: Sequence[str], log_path: Path) -> Dict[str, Any]:
    gpu: Optional[str] = None
    try:
        completed = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode == 0:
            gpu = " | ".join(line.strip() for line in completed.stdout.splitlines() if line.strip())
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        gpu = None
    try:
        git_commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
            timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip() or None
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        git_commit = None
    vm = psutil.virtual_memory()
    packages = {
        name: _package_version(name)
        for name in ("torch", "torchvision", "easyocr", "numpy", "opencv-python",
                     "opencv-python-headless", "Pillow", "soundfile", "sounddevice",
                     "loguru", "keyboard", "PyAutoGUI", "num2words",
                     "ruaccent", "onnxruntime", "razdel", "pymorphy3",
                     "psutil", "pytest")
    }
    return {
        "date": dt.datetime.now().isoformat(timespec="seconds"),
        "label": args.label or Path(args.json).stem,
        "sections": list(sections),
        "text_repeats": args.text_repeats,
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": {"logical": psutil.cpu_count(logical=True),
                      "physical": psutil.cpu_count(logical=False)},
        "ram_gb": round(vm.total / (1024 ** 3), 1),
        "gpu_nvidia_smi": gpu,
        "git_commit": git_commit,
        "cwd": str(Path.cwd()),
        "project_root": str(ROOT),
        "packages": packages,
        "log_path": str(log_path),
        "fixtures_dir": str(FIXTURES),
    }


def _flatten(prefix: str, value: Any) -> Iterable[Tuple[str, Any]]:
    if isinstance(value, dict):
        for key, child in value.items():
            if prefix == "" and key in {"section", "worker_log", "traceback"}:
                continue
            yield from _flatten(f"{prefix}.{key}" if prefix else key, child)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _flatten(f"{prefix}[{index}]", child)
    else:
        yield prefix, value


def _summary_rows(section: str, payload: Dict[str, Any]) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    skip = {"section", "status", "worker_log", "traceback", "error", "elapsed_s",
            "elapsed_wall_s", "returncode", "peak_rss_mb", "peak_wset_mb", "text_repeats",
            "control_outputs", "recognized_text", "first_recognized_text", "ready_line",
            "time_to_first_sound_note", "command", "mode", "implementation"}
    for key, value in _flatten("", payload):
        if key.split(".")[0] in skip:
            continue
        if isinstance(value, (int, float, bool)) or (isinstance(value, str) and len(value) <= 80):
            rows.append((key, str(value)))
    for key in ("elapsed_s", "peak_rss_mb", "peak_wset_mb"):
        if key in payload:
            rows.append((key, str(payload[key])))
    return [(f"{section}.{key}", value) for key, value in rows]


def _write_markdown(path: Path, meta: Dict[str, Any], results: Dict[str, Any],
                    rows: Sequence[Tuple[str, str]]) -> None:
    lines = [
        f"# ScreenSpeecher benchmark: {meta['label']}",
        "",
        f"- Date: {meta['date']}",
        f"- Python: {meta['python']}",
        f"- Platform: {meta['platform']}",
        f"- CPU: {meta['processor']} ({meta['cpu_count']['logical']} logical / "
        f"{meta['cpu_count']['physical']} physical cores)",
        f"- RAM: {meta['ram_gb']} GB",
        f"- GPU (nvidia-smi): {meta['gpu_nvidia_smi']}",
        f"- Torch: {meta['packages'].get('torch')} (see JSON import section for CUDA availability)",
        f"- Git commit: {meta['git_commit']}",
        f"- Log: {meta['log_path']}",
        "",
        "## Results",
        "",
        "| Section.metric | Value |",
        "|---|---|",
    ]
    for key, value in rows:
        lines.append(f"| {key} | {value.replace('|', '/')} |")
    lines.append("")
    lines.append("Each section runs in its own process; peak_rss_mb/peak_wset_mb are "
                 "process-wide peaks for that section.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _parent_main(args: argparse.Namespace) -> int:
    stamp = _now_stamp()
    log_path = (_temp_dir() / f"bench-{stamp}.log").resolve()
    logger = configure_logging(LOGGER_NAME, log_path)
    json_path = Path(args.json) if args.json else (RESULTS_DIR / f"run-{stamp}.json")
    json_path = json_path if json_path.is_absolute() else (Path.cwd() / json_path)
    json_path = json_path.resolve()
    md_path = Path(args.md) if args.md else json_path.with_suffix(".md")
    md_path = md_path if md_path.is_absolute() else (Path.cwd() / md_path)
    md_path = md_path.resolve()
    sections = list(SECTION_NAMES) if args.sections == "all" else [
        item.strip() for item in args.sections.split(",") if item.strip()
    ]
    unknown = [name for name in sections if name not in SECTION_NAMES]
    if unknown:
        logger.error("unknown section(s): %s", ", ".join(unknown))
        return 2
    logger.info("START bench.py label=%s sections=%s json=%s md=%s log=%s",
                args.label or json_path.stem, ",".join(sections), json_path, md_path, log_path)
    logger.info("cwd=%s root=%s python=%s", Path.cwd(), ROOT, sys.executable)
    args.json = json_path
    args.label = args.label or json_path.stem
    meta = _collect_meta(args, sections, log_path)
    results: Dict[str, Any] = {}
    all_ok = True
    for section in sections:
        timeout = args.timeout or DEFAULT_TIMEOUTS[section]
        result = _run_worker(section, args, timeout, logger, log_path)
        results[section] = result
        if result.get("status") != "ok":
            all_ok = False
    rows: List[Tuple[str, str]] = []
    for section in sections:
        rows.extend(_summary_rows(section, results[section]))
    document = {"meta": meta, "results": results}
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    _write_markdown(md_path, meta, results, rows)
    for key, value in rows:
        logger.info("SUMMARY %s = %s", key, value)
    logger.info("WROTE json=%s md=%s", json_path, md_path)
    status = "OK" if all_ok else "ERROR"
    logger.info("RESULT: %s sections=%s elapsed_log=%s json_sha256=%s md_sha256=%s log=%s",
                status, ",".join(sections), _now_stamp(), _sha256(json_path), _sha256(md_path),
                log_path)
    return 0 if all_ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--worker", choices=SECTION_NAMES, help=argparse.SUPPRESS)
    parser.add_argument("--result-json", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker-log", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--json", type=Path, help="output JSON (default: benchmarks/results/run-<date>.json)")
    parser.add_argument("--md", type=Path, help="output Markdown (default: next to JSON)")
    parser.add_argument("--label", help="report label")
    parser.add_argument("--sections", default="all",
                        help="comma-separated: import,text,ocr,tts,sr,startup or all")
    parser.add_argument("--text-repeats", type=int, default=None,
                        help="override repeats for all text sizes (default: 3/3/1)")
    parser.add_argument("--text-sizes", default="100,500,1000",
                        help="comma-separated text fixture sizes (default: 100,500,1000)")
    parser.add_argument("--timeout", type=int, default=0,
                        help="override per-section timeout in seconds")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.text_sizes = [int(item.strip()) for item in str(args.text_sizes).split(",") if item.strip()]
    if args.worker:
        return _worker_main(args)
    return _parent_main(args)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
