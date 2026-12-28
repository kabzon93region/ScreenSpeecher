from __future__ import annotations

from pathlib import Path

from screenspeecher.stresser import RuAccentStresser, ruaccent_workdir


class FakeAccentizer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def process_all(self, text: str) -> str:
        self.calls.append(text)
        return f"test:{text}"


def test_stress_text_delegates_to_ruaccent() -> None:
    accentizer = FakeAccentizer()
    stresser = RuAccentStresser(accentizer)
    assert stresser.stress_text("привет") == "test:привет"
    assert accentizer.calls == ["привет"]


def test_empty_text_does_not_call_ruaccent() -> None:
    accentizer = FakeAccentizer()
    stresser = RuAccentStresser(accentizer)
    assert stresser.stress_text("") == ""
    assert accentizer.calls == []


def test_workdir_can_be_overridden(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "custom"
    monkeypatch.setenv("SCREENSPEECHER_RUACCENT_DIR", str(target))
    assert ruaccent_workdir() == target


def test_workdir_defaults_to_local_app_data(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SCREENSPEECHER_RUACCENT_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert ruaccent_workdir() == tmp_path / "ScreenSpeecher" / "ruaccent"
