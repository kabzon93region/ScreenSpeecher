from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from screenspeecher.config import Settings
from screenspeecher.tts import (
    TtsCancelled, TtsError, TtsLoadError, TtsModel, TtsPipeline,
    TtsPlaybackError, TtsTextTooLongError, load_tts, split_for_tts,
)

TEXT = "Первое предложение. Второе предложение. Третье предложение."
CHUNK_CHARS = 25


def test_split_empty_and_whitespace() -> None:
    assert split_for_tts("") == []
    assert split_for_tts("   \n\t ") == []


def test_split_short_text_is_one_chunk() -> None:
    assert split_for_tts("Привет. Как дела?") == ["Привет. Как дела?"]


def test_split_prefers_sentence_boundaries() -> None:
    assert split_for_tts(TEXT, CHUNK_CHARS) == [
        "Первое предложение.", "Второе предложение.", "Третье предложение.",
    ]


def test_split_keeps_ellipsis_pauses_with_next_sentence() -> None:
    chunks = split_for_tts("Привет. … Как дела? … Хорошо!", max_chars=15)
    assert chunks == ["Привет.", "… Как дела?", "… Хорошо!"]


def test_split_long_sentence_between_words() -> None:
    text = " ".join(["слово"] * 12)
    chunks = split_for_tts(text, max_chars=20)
    assert len(chunks) >= 2
    assert all(len(chunk) <= 20 for chunk in chunks)
    assert " ".join(chunks) == text


def test_split_does_not_break_stress_markers() -> None:
    text = "Ц+ена рубл+ей. Дост+авка беспл+атна."
    chunks = split_for_tts(text, max_chars=12)
    assert all(len(chunk) <= 12 for chunk in chunks)
    assert " ".join(chunks) == text
    joined_tokens = [token for chunk in chunks for token in chunk.split()]
    assert "Ц+ена" in joined_tokens
    assert "рубл+ей." in joined_tokens
    assert "беспл+атна." in joined_tokens
    assert not any(chunk.endswith("+") for chunk in chunks)


def test_split_does_not_break_space_separated_numbers() -> None:
    chunks = split_for_tts("Цена 150 000 рублей за 2 500 штук.", max_chars=25)
    assert chunks == ["Цена 150 000 рублей за", "2 500 штук."]


def test_split_keeps_very_long_token_intact() -> None:
    token = "сверхдлинноеслово"
    assert split_for_tts(token, max_chars=5) == [token]


def test_split_paragraphs_at_preferred_boundary() -> None:
    chunks = split_for_tts("Первый абзац.\n\nВторой абзац.", max_chars=15)
    assert chunks == ["Первый абзац.", "Второй абзац."]


def test_split_default_chunk_limit_on_long_processed_text() -> None:
    text = (Path(__file__).resolve().parents[1] / "benchmarks" / "fixtures"
            / "tts_1000.txt").read_text(encoding="utf-8").strip()
    chunks = split_for_tts(text)
    assert len(chunks) >= 3
    assert all(len(chunk) <= 350 for chunk in chunks)
    assert " ".join(chunks) == text


def test_split_rejects_non_positive_limit() -> None:
    with pytest.raises(ValueError):
        split_for_tts("текст", max_chars=0)


class FakeContext:
    def __init__(self) -> None:
        self.cancelled = False
        self.progress: list[tuple[str, str, float | None]] = []

    def is_cancelled(self) -> bool:
        return self.cancelled

    def report_progress(self, stage: str, message: str = "",
                        fraction: float | None = None) -> None:
        self.progress.append((stage, message, fraction))


class FakeAudioPlayer:
    def __init__(self, finish_after_checks: int = 2) -> None:
        self.playing = False
        self.finish_after_checks = finish_after_checks
        self.checks = 0
        self.play_calls: list[Path] = []
        self.stop_calls = 0
        self.errors: list[BaseException] = []
        self.error_after_play: dict[int, BaseException] = {}

    @property
    def is_playing(self) -> bool:
        if not self.playing:
            return False
        self.checks += 1
        if self.checks >= self.finish_after_checks:
            self.playing = False
            return False
        return True

    def play(self, path) -> None:
        path = Path(path)
        assert path.is_file(), f"missing chunk file: {path}"
        self.play_calls.append(path)
        self.playing = True
        self.checks = 0
        if len(self.play_calls) in self.error_after_play:
            self.errors.append(self.error_after_play[len(self.play_calls)])

    def stop(self) -> None:
        self.stop_calls += 1
        self.playing = False
        self.checks = 0

    def consume_error(self):
        if self.errors:
            return self.errors.pop(0)
        return None


class FakeTTS:
    def __init__(self, arrays: list[np.ndarray], audio: FakeAudioPlayer, *,
                 fail_index: int | None = None,
                 cancel_context: FakeContext | None = None,
                 cancel_index: int | None = None) -> None:
        self.arrays = arrays
        self.audio = audio
        self.fail_index = fail_index
        self.cancel_context = cancel_context
        self.cancel_index = cancel_index
        self.calls: list[str] = []
        self.playing_at_call: list[bool] = []

    def synthesize(self, text: str) -> np.ndarray:
        index = len(self.calls)
        self.calls.append(text)
        self.playing_at_call.append(self.audio.playing)
        if self.cancel_context is not None and index == self.cancel_index:
            self.cancel_context.cancelled = True
        if self.fail_index is not None and index == self.fail_index:
            raise RuntimeError("fake TTS error")
        return self.arrays[index]


def make_arrays(count: int) -> list[np.ndarray]:
    lengths = [100, 50, 150, 80, 120]
    return [np.linspace(-0.5, 0.5, lengths[i % len(lengths)], dtype=np.float32)
            for i in range(count)]


def make_pipeline(tmp_path: Path, text: str, arrays: list[np.ndarray], *,
                  fail_index: int | None = None,
                  cancel_index: int | None = None,
                  error_after_play: dict[int, BaseException] | None = None,
                  max_chars: int = 6000):
    context = FakeContext()
    audio = FakeAudioPlayer()
    if error_after_play:
        audio.error_after_play = error_after_play
    tts = FakeTTS(arrays, audio, fail_index=fail_index,
                  cancel_context=context, cancel_index=cancel_index)
    pipeline = TtsPipeline(
        tts, audio, chunk_chars=CHUNK_CHARS, max_chars=max_chars,
        sleep=lambda _: None, poll_interval=0.001,
    )
    final = tmp_path / "final_audio.wav"
    result = pipeline.run(text, tmp_path / "task", final, context)
    return result, audio, tts, context, final


def test_pipeline_synthesizes_next_chunk_while_previous_plays(tmp_path: Path) -> None:
    result, audio, tts, context, final = make_pipeline(tmp_path, TEXT,
                                                       make_arrays(3))
    assert len(result.chunk_texts) == 3
    assert len(audio.play_calls) == 3
    assert audio.play_calls == list(result.chunk_files)
    assert tts.playing_at_call == [False, True, True]
    assert result.first_audio_s is not None
    assert final.is_file()
    assert any(stage == "speaking" for stage, _, _ in context.progress)
    assert sum(1 for stage, _, _ in context.progress if stage == "tts") == 3
    assert audio.stop_calls == 0

    combined = np.concatenate([np.linspace(-0.5, 0.5, n, dtype=np.float32)
                               for n in (100, 50, 150)])
    written, sample_rate = sf.read(str(final), dtype="float32")
    assert sample_rate == 48000
    assert len(written) == len(combined)
    assert np.allclose(written, combined, atol=1e-3)


def test_pipeline_cancel_stops_audio_and_does_not_play_next(tmp_path: Path) -> None:
    arrays = make_arrays(3)
    context = FakeContext()
    audio = FakeAudioPlayer()
    tts = FakeTTS(arrays, audio, cancel_context=context, cancel_index=1)
    pipeline = TtsPipeline(tts, audio, chunk_chars=CHUNK_CHARS,
                           sleep=lambda _: None, poll_interval=0.001)
    final = tmp_path / "final_audio.wav"
    with pytest.raises(TtsCancelled):
        pipeline.run(TEXT, tmp_path / "task", final, context)
    assert len(audio.play_calls) == 1
    assert audio.stop_calls >= 1
    assert not final.exists()
    assert any(stage == "speaking" for stage, _, _ in context.progress)


def test_pipeline_synthesis_error_stops_playback_and_reports_chunk(tmp_path: Path) -> None:
    arrays = make_arrays(3)
    context = FakeContext()
    audio = FakeAudioPlayer()
    tts = FakeTTS(arrays, audio, fail_index=1)
    pipeline = TtsPipeline(tts, audio, chunk_chars=CHUNK_CHARS,
                           sleep=lambda _: None, poll_interval=0.001)
    final = tmp_path / "final_audio.wav"
    with pytest.raises(TtsError) as info:
        pipeline.run(TEXT, tmp_path / "task", final, context)
    assert "порции 2/3" in str(info.value)
    assert "fake TTS error" in str(info.value)
    assert len(audio.play_calls) == 1
    assert audio.stop_calls >= 1
    assert not final.exists()


def test_pipeline_playback_error_is_reported(tmp_path: Path) -> None:
    arrays = make_arrays(3)
    context = FakeContext()
    audio = FakeAudioPlayer()
    audio.error_after_play = {1: RuntimeError("no output device")}
    tts = FakeTTS(arrays, audio)
    pipeline = TtsPipeline(tts, audio, chunk_chars=CHUNK_CHARS,
                           sleep=lambda _: None, poll_interval=0.001)
    final = tmp_path / "final_audio.wav"
    with pytest.raises(TtsPlaybackError) as info:
        pipeline.run(TEXT, tmp_path / "task", final, context)
    assert "no output device" in str(info.value)
    assert audio.stop_calls >= 1
    assert not final.exists()


def test_pipeline_rejects_too_long_text(tmp_path: Path) -> None:
    context = FakeContext()
    audio = FakeAudioPlayer()
    tts = FakeTTS(make_arrays(2), audio)
    pipeline = TtsPipeline(tts, audio, chunk_chars=10, max_chars=10,
                           sleep=lambda _: None, poll_interval=0.001)
    final = tmp_path / "final.wav"
    with pytest.raises(TtsTextTooLongError):
        pipeline.run("Этот текст длиннее десяти символов", tmp_path / "task", final,
                     context)
    assert tts.calls == []
    assert not final.exists()


class RaggedContext:
    """Minimal context without progress reporting."""

    def __init__(self) -> None:
        self.cancelled = False

    def is_cancelled(self) -> bool:
        return self.cancelled


def test_pipeline_works_without_progress_context(tmp_path: Path) -> None:
    arrays = make_arrays(3)
    context = RaggedContext()
    audio = FakeAudioPlayer()
    tts = FakeTTS(arrays, audio)
    pipeline = TtsPipeline(tts, audio, chunk_chars=CHUNK_CHARS,
                           sleep=lambda _: None, poll_interval=0.001)
    final = tmp_path / "final_audio.wav"
    result = pipeline.run(TEXT, tmp_path / "task", final, context)
    assert result.final_audio == final
    assert final.is_file()


class FakeRawModel:
    def __init__(self) -> None:
        self.calls = []

    def apply_tts(self, *, text=None, ssml_text=None, speaker, sample_rate):
        self.calls.append((text, ssml_text, speaker, sample_rate))
        return np.ones(8, dtype=np.float32)


def test_load_tts_uses_path_loader_and_wraps_model(tmp_path: Path) -> None:
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"fake model")
    settings = replace(Settings(), tts_model_path=model_path,
                       tts_sample_rate=48000, tts_speaker="kseniya",
                       tts_rate="fast")
    raw = FakeRawModel()
    loaded_paths = []

    def loader(path):
        loaded_paths.append(Path(path))
        return raw

    model = load_tts(settings, model_loader=loader)
    assert isinstance(model, TtsModel)
    assert loaded_paths == [model_path]
    assert model.rate == "fast"
    audio = model.synthesize("Привет")
    assert audio.shape == (8,)
    assert raw.calls == [(
        None, '<speak><prosody rate="115%">Привет</prosody></speak>',
        "kseniya", 48000,
    )]


def test_tts_model_uses_ssml_with_pauses_and_escapes_text() -> None:
    raw = FakeRawModel()
    model = TtsModel(raw, rate="medium")
    model.synthesize("Привет & <мир>")
    assert raw.calls[-1] == (
        None,
        "<speak>Привет &amp; &lt;мир&gt;</speak>",
        "xenia",
        48000,
    )

    model.set_rate("fast")
    model.synthesize("Привет & <мир>\x0b")
    assert raw.calls[-1] == (
        None,
        '<speak><prosody rate="115%">Привет &amp; &lt;мир&gt;</prosody></speak>',
        "xenia",
        48000,
    )


def test_tts_model_inserts_audible_comma_and_dash_pauses() -> None:
    raw = FakeRawModel()
    model = TtsModel(raw, rate="medium")
    model.synthesize("Он сказал, что придёт; потом добавил … — я не уверен.")
    assert raw.calls[-1] == (
        None,
        "<speak>Он сказал,<break time=\"320ms\"/> что придёт;"
        "<break time=\"400ms\"/> потом добавил<break time=\"500ms\"/> "
        "— я не уверен.</speak>",
        "xenia",
        48000,
    )


def test_tts_model_keeps_code_and_unspaced_punctuation_intact() -> None:
    raw = FakeRawModel()
    model = TtsModel(raw, rate="medium")
    model.synthesize("bash /media/mint/Ventoy /bios-diag.sh 1,5")
    assert raw.calls[-1][1] == (
        "<speak>bash /media/mint/Ventoy /bios-diag.sh 1,5</speak>"
    )
    assert "<break" not in raw.calls[-1][1]


def test_tts_model_rejects_unknown_or_removed_rate() -> None:
    raw = FakeRawModel()
    for rate in ("turbo", "x-fast"):
        with pytest.raises(ValueError):
            TtsModel(raw, rate=rate)
    model = TtsModel(raw, rate="medium")
    for rate in ("turbo", "x-fast"):
        with pytest.raises(ValueError):
            model.set_rate(rate)


def test_tts_model_changes_speaker_for_next_chunks() -> None:
    raw = FakeRawModel()
    model = TtsModel(raw, rate="medium")
    model.set_speaker("baya")
    model.synthesize("Привет")
    assert raw.calls[-1][2] == "baya"
    with pytest.raises(ValueError):
        model.set_speaker("narrator")


def test_load_tts_downloads_missing_model(tmp_path: Path) -> None:
    model_path = tmp_path / "model.pt"
    settings = replace(Settings(), tts_model_path=model_path,
                       download_timeout_s=12, download_retries=2)
    downloads = []

    def downloader(url, dest, timeout=60, retries=3, **kwargs):
        downloads.append((url, Path(dest), timeout, retries))
        Path(dest).write_bytes(b"model bytes")

    raw = FakeRawModel()
    model = load_tts(settings, model_loader=lambda path: raw, downloader=downloader)
    assert len(downloads) == 1
    assert downloads[0][1] == model_path
    assert downloads[0][2] == 12
    assert downloads[0][3] == 2
    assert model_path.read_bytes() == b"model bytes"


def test_load_tts_failure_has_clear_error(tmp_path: Path) -> None:
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"bad")
    settings = replace(Settings(), tts_model_path=model_path)

    def loader(path):
        raise ValueError("corrupt archive")

    with pytest.raises(TtsLoadError) as info:
        load_tts(settings, model_loader=loader)
    assert "corrupt archive" in str(info.value)
