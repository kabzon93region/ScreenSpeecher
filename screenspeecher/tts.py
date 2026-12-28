"""Silero TTS loading, text splitting and pipelined synthesis/playback."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple, Union
from xml.sax.saxutils import escape as xml_escape

import numpy as np

from screenspeecher.config import (
    DEFAULT_TTS_RATE,
    DEFAULT_TTS_SPEAKER,
    VALID_TTS_RATES,
    VALID_TTS_SPEAKERS,
    Settings,
)
from screenspeecher.download import download_file

logger = logging.getLogger(__name__)

SILERO_TTS_URL = "https://models.silero.ai/models/tts/ru/v4_ru.pt"

_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?…])\s+")
_HAS_WORD_RE = re.compile(r"[0-9A-Za-zА-Яа-яЁё]")
_TOKEN_RE = re.compile(r"\d+(?:[ \u00a0]\d+)+|\S+")
_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
# Silero accepts percentage prosody values. 115% is a measured middle ground
# between normal speech and the old fast=120% mode (about 12% shorter than normal).
_SSML_RATES = {"fast": "115%"}
# Silero's plain-text comma pause is only a few tens of milliseconds and the
# explanatory-dash pause is easy to lose when a long chunk is synthesized.  Add
# explicit SSML pauses so commas and dashes remain audible in both rates.
_SSML_COMMA_PAUSE_MS = 320
_SSML_SEMICOLON_PAUSE_MS = 400
_SSML_DASH_PAUSE_MS = 500
_SSML_DASH_RE = re.compile(r"(?<=\S)(?:\s*…\s*|\s+)([—–-])\s+")
_SSML_COMMA_RE = re.compile(r",(\s+)")
_SSML_SEMICOLON_RE = re.compile(r";(\s+)")
# Private-use sentinels let us insert real tags after XML escaping without
# confusing the semicolon inside entities such as ``&amp;`` with punctuation.
_SSML_DASH_MARK = "\ue000"
_SSML_COMMA_MARK = "\ue001"
_SSML_SEMICOLON_MARK = "\ue002"


def _check_tts_rate(rate: str) -> str:
    if rate not in VALID_TTS_RATES:
        raise ValueError(
            f"Unsupported TTS rate {rate!r}; expected one of {VALID_TTS_RATES}"
        )
    return rate


def _ssml_with_pauses(text: str, rate: Optional[str] = None) -> str:
    """Return escaped Silero SSML with explicit comma and dash pauses.

    Text is escaped first; only then are real ``<break>`` tags inserted.  A
    spaced dash (including the `` … — `` marker added by text preparation) gets
    a pause before it, while a comma or semicolon keeps its punctuation and
    gets a pause after it.  Unspaced hyphens (code paths, compound words) and
    punctuation without a following space are left untouched.
    """
    marked = _XML_ILLEGAL_RE.sub("", text)
    marked = _SSML_DASH_RE.sub(
        lambda match: (
            f'{_SSML_DASH_MARK} {match.group(1)} '
        ),
        marked,
    )
    marked = _SSML_COMMA_RE.sub(
        lambda match: (
            f',{_SSML_COMMA_MARK}{match.group(1)}'
        ),
        marked,
    )
    marked = _SSML_SEMICOLON_RE.sub(
        lambda match: (
            f';{_SSML_SEMICOLON_MARK}{match.group(1)}'
        ),
        marked,
    )
    safe = xml_escape(marked)
    safe = safe.replace(
        _SSML_DASH_MARK, f'<break time="{_SSML_DASH_PAUSE_MS}ms"/>',
    ).replace(
        _SSML_COMMA_MARK, f'<break time="{_SSML_COMMA_PAUSE_MS}ms"/>',
    ).replace(
        _SSML_SEMICOLON_MARK, f'<break time="{_SSML_SEMICOLON_PAUSE_MS}ms"/>',
    )
    if rate is None:
        return f"<speak>{safe}</speak>"
    return f'<speak><prosody rate="{rate}">{safe}</prosody></speak>'


class TtsError(RuntimeError):
    """Base error for TTS loading and speech queue failures."""


class TtsLoadError(TtsError):
    """The Silero model could not be downloaded or loaded."""


class TtsTextTooLongError(TtsError):
    """The selected text exceeds the configured total limit."""


class TtsPlaybackError(TtsError):
    """Playback reported a device/stream error."""


class TtsCancelled(TtsError):
    """The speech queue was cancelled by the user or application."""


def _sentence_units(text: str) -> List[str]:
    parts = [part.strip() for part in _SENTENCE_BOUNDARY_RE.split(text) if part.strip()]
    units: List[str] = []
    pending: List[str] = []
    for part in parts:
        if _HAS_WORD_RE.search(part):
            if pending:
                part = " ".join([*pending, part])
                pending.clear()
            units.append(part)
        else:
            pending.append(part)
    if pending:
        if units:
            units[-1] = units[-1] + " " + " ".join(pending)
        else:
            units.append(" ".join(pending))
    return units


def _split_long_unit(unit: str, max_chars: int) -> List[str]:
    if len(unit) <= max_chars:
        return [unit]
    tokens = _TOKEN_RE.findall(unit)
    chunks: List[str] = []
    current = ""
    for token in tokens:
        if not current:
            current = token
        elif len(current) + 1 + len(token) <= max_chars:
            current = current + " " + token
        else:
            chunks.append(current)
            current = token
    if current:
        chunks.append(current)
    return chunks


def split_for_tts(text: str, max_chars: int = 350) -> List[str]:
    """Split prepared TTS text into chunks of at most *max_chars*.

    Sentence/pause boundaries are preferred; an over-long sentence is split
    between whitespace-separated tokens.  Tokens are never cut in the middle,
    so stress markers (``+`` before a vowel) and number groups stay intact.
    A single token longer than *max_chars* is returned as its own chunk.
    """
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if not text or not text.strip():
        return []
    stripped = text.strip()
    chunks: List[str] = []
    current = ""
    for sentence in _sentence_units(stripped):
        for piece in _split_long_unit(sentence, max_chars):
            if not current:
                current = piece
            elif len(current) + 1 + len(piece) <= max_chars:
                current = current + " " + piece
            else:
                chunks.append(current)
                current = piece
    if current:
        chunks.append(current)
    return chunks


@dataclass(frozen=True)
class TtsRunResult:
    chunk_files: Tuple[Path, ...]
    final_audio: Path
    chunk_texts: Tuple[str, ...]
    first_audio_s: Optional[float]


class TtsModel:
    """Thin wrapper over the pickled Silero model (CPU by default).

    Supported rates are ``medium`` (normal) and ``fast`` (about 1.14×, using
    Silero's ``115%`` prosody rate).  Both rates use SSML so explicit pauses
    after commas/semicolons and before explanatory dashes are applied without
    changing the voice pitch.
    """

    def __init__(self, model: Any, *, sample_rate: int = 48000,
                 speaker: str = DEFAULT_TTS_SPEAKER,
                 rate: str = DEFAULT_TTS_RATE) -> None:
        self._model = model
        self.sample_rate = int(sample_rate)
        self.speaker = speaker
        self.rate = _check_tts_rate(rate)

    def set_rate(self, rate: str) -> None:
        """Change the speaking rate used by subsequent chunks."""
        self.rate = _check_tts_rate(rate)

    def set_speaker(self, speaker: str) -> None:
        """Change the Silero voice used by subsequent chunks."""
        if speaker not in VALID_TTS_SPEAKERS:
            raise ValueError(
                f"Unsupported TTS speaker {speaker!r}; "
                f"expected one of {VALID_TTS_SPEAKERS}"
            )
        self.speaker = speaker

    def synthesize(self, text: str) -> np.ndarray:
        ssml_rate = _SSML_RATES.get(self.rate)
        audio = self._model.apply_tts(
            ssml_text=_ssml_with_pauses(text, ssml_rate),
            speaker=self.speaker, sample_rate=self.sample_rate,
        )
        if hasattr(audio, "detach"):
            audio = audio.detach().cpu().numpy()
        else:
            audio = np.asarray(audio)
        array = np.asarray(audio, dtype=np.float32)
        if array.ndim == 2 and array.shape[1] == 1:
            array = array[:, 0]
        return array


def _default_model_loader(path: Path) -> Any:
    import torch

    model = torch.package.PackageImporter(str(path)).load_pickle("tts_models", "model")
    model.to("cpu")
    return model


def load_tts(
    settings: Settings,
    *,
    model_loader: Optional[Callable[[Path], Any]] = None,
    downloader: Callable[..., None] = download_file,
) -> TtsModel:
    """Load Silero TTS (downloading the model atomically if it is missing)."""
    path = Path(settings.tts_model_path)
    try:
        if not path.is_file():
            downloader(SILERO_TTS_URL, path, timeout=settings.download_timeout_s,
                       retries=settings.download_retries)
        loader = model_loader or _default_model_loader
        raw_model = loader(path)
    except Exception as exc:  # noqa: BLE001 - wrapped into a clear loader error
        raise TtsLoadError(f"Не удалось загрузить Silero TTS: {exc}") from exc
    logger.info("Silero TTS loaded from %s (rate=%s)", path, settings.tts_rate)
    return TtsModel(raw_model, sample_rate=settings.tts_sample_rate,
                    speaker=settings.tts_speaker, rate=settings.tts_rate)


class TtsPipeline:
    """Synthesize chunk i+1 while chunk i is playing.

    The first chunk is played immediately after it is synthesized.  A
    cooperative cancellation check is performed before each chunk and while
    waiting for playback.  A synthesis/playback error stops the queue and
    raises a :class:`TtsError` with the chunk number and reason.
    """

    def __init__(
        self,
        model: Any,
        audio_player: Any,
        *,
        chunk_chars: int = 350,
        max_chars: int = 6000,
        sample_rate: int = 48000,
        poll_interval: float = 0.02,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if chunk_chars <= 0:
            raise ValueError("chunk_chars must be positive")
        if max_chars <= 0:
            raise ValueError("max_chars must be positive")
        self.model = model
        self.audio_player = audio_player
        self.chunk_chars = int(chunk_chars)
        self.max_chars = int(max_chars)
        self.sample_rate = int(sample_rate)
        self.poll_interval = max(0.001, float(poll_interval))
        self.sleep = sleep

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def run(
        self,
        text: str,
        task_dir: Union[str, Path],
        final_audio_path: Union[str, Path],
        ctx: Any = None,
    ) -> TtsRunResult:
        started = time.perf_counter()
        if len(text) > self.max_chars:
            raise TtsTextTooLongError(
                f"Текст слишком длинный: {len(text)} символов при лимите {self.max_chars}"
            )
        chunks = split_for_tts(text, self.chunk_chars)
        if not chunks:
            raise TtsError("Нет текста для озвучивания")
        task_directory = Path(task_dir)
        final_path = Path(final_audio_path)
        task_directory.mkdir(parents=True, exist_ok=True)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        final_tmp = task_directory / "audio_full.wav"
        chunk_paths: List[Path] = []
        first_audio_s: Optional[float] = None
        writer = None

        try:
            import soundfile as sf

            writer = sf.SoundFile(
                str(final_tmp), mode="w", samplerate=self.sample_rate,
                channels=1, subtype="PCM_16", format="WAV",
            )
            self._check_cancel(ctx)
            self._report(ctx, "tts", f"Синтез порции 1/{len(chunks)}", 0.0)
            first_audio = self._synthesize(chunks[0], 0, len(chunks))
            first_path = self._write_chunk(first_audio, 0, task_directory, writer, sf)
            chunk_paths.append(first_path)
            self._check_cancel(ctx)
            self._raise_audio_error()
            self.audio_player.play(first_path)
            first_audio_s = time.perf_counter() - started
            self._report(ctx, "speaking", "Озвучивание началось")

            for index in range(1, len(chunks)):
                self._check_cancel(ctx)
                self._raise_audio_error()
                self._report(ctx, "tts",
                             f"Синтез порции {index + 1}/{len(chunks)}",
                             index / len(chunks))
                audio = self._synthesize(chunks[index], index, len(chunks))
                chunk_path = self._write_chunk(
                    audio, index, task_directory, writer, sf
                )
                chunk_paths.append(chunk_path)
                self._check_cancel(ctx)
                self._wait_for_playback(ctx)
                self._check_cancel(ctx)
                self._raise_audio_error()
                self.audio_player.play(chunk_path)

            self._wait_for_playback(ctx)
            self._check_cancel(ctx)
            self._raise_audio_error()
            writer.close()
            writer = None
            final_tmp.replace(final_path)
        except TtsError:
            self._safe_stop()
            if writer is not None:
                try:
                    writer.close()
                except Exception as exc:  # noqa: BLE001 - cleanup best effort
                    logger.warning("Failed to close partial audio file: %s", exc)
            raise
        except BaseException as exc:  # noqa: BLE001 - wrap unexpected failures
            self._safe_stop()
            if writer is not None:
                try:
                    writer.close()
                except Exception as close_exc:  # noqa: BLE001
                    logger.warning("Failed to close partial audio file: %s", close_exc)
            raise TtsError(f"Ошибка озвучивания: {exc}") from exc

        logger.info(
            "TTS queue completed: chunks=%d chars=%d first_audio=%s",
            len(chunk_paths), len(text),
            "n/a" if first_audio_s is None else f"{first_audio_s:.2f}s",
        )
        return TtsRunResult(
            chunk_files=tuple(chunk_paths),
            final_audio=final_path,
            chunk_texts=tuple(chunks),
            first_audio_s=first_audio_s,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _synthesize(self, text: str, index: int, total: int) -> np.ndarray:
        try:
            audio = self.model.synthesize(text)
            array = np.asarray(audio, dtype=np.float32)
            if array.ndim == 2 and array.shape[1] == 1:
                array = array[:, 0]
            if array.ndim != 1:
                raise ValueError("expected mono audio")
            if array.size == 0:
                raise ValueError("TTS returned empty audio")
            return array
        except Exception as exc:  # noqa: BLE001 - wrapped for UI status
            logger.exception("TTS synthesis failed for chunk %d/%d", index + 1, total)
            raise TtsError(
                f"Ошибка синтеза порции {index + 1}/{total}: {exc}"
            ) from exc

    def _write_chunk(self, audio: np.ndarray, index: int, task_dir: Path,
                     writer: Any, sf: Any) -> Path:
        path = task_dir / f"tts_{index:03d}.wav"
        try:
            sf.write(str(path), audio, self.sample_rate, subtype="PCM_16",
                     format="WAV")
            writer.write(audio)
            writer.flush()
        except Exception as exc:  # noqa: BLE001
            raise TtsError(
                f"Не удалось записать звук порции {index + 1}: {exc}"
            ) from exc
        return path

    def _wait_for_playback(self, ctx: Any) -> None:
        while self.audio_player.is_playing:
            self._check_cancel(ctx)
            self._raise_audio_error()
            self.sleep(self.poll_interval)
        self._check_cancel(ctx)
        self._raise_audio_error()

    def _check_cancel(self, ctx: Any) -> None:
        if ctx is None:
            return
        is_cancelled = getattr(ctx, "is_cancelled", None)
        if callable(is_cancelled) and is_cancelled():
            self._safe_stop()
            raise TtsCancelled("Озвучивание отменено")

    def _raise_audio_error(self) -> None:
        error = self.audio_player.consume_error()
        if error is not None:
            raise TtsPlaybackError(f"Ошибка воспроизведения: {error}") from error

    def _safe_stop(self) -> None:
        try:
            self.audio_player.stop()
        except Exception as exc:  # noqa: BLE001 - best effort during errors
            logger.warning("Failed to stop audio playback: %s", exc)

    def _report(self, ctx: Any, stage: str, message: str,
                fraction: Optional[float] = None) -> None:
        if ctx is None:
            return
        report = getattr(ctx, "report_progress", None)
        if callable(report):
            report(stage, message, fraction)


__all__ = [
    "SILERO_TTS_URL", "TtsCancelled", "TtsError", "TtsLoadError", "TtsModel",
    "TtsPipeline", "TtsPlaybackError", "TtsRunResult", "TtsTextTooLongError",
    "load_tts", "split_for_tts",
]
