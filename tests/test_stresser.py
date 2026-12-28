from __future__ import annotations

from pathlib import Path

import pytest

from screenspeecher import stresser as stresser_module
from screenspeecher.stresser import (
    RuAccentStresser,
    _local_ruaccent_root,
    ruaccent_workdir,
)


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


def test_plural_vse_is_pinned_before_ruaccent() -> None:
    accentizer = FakeAccentizer()
    stresser = RuAccentStresser(accentizer)
    stresser.stress_text("И все уже давно спали.")
    assert accentizer.calls == ["И вс+е уже давно спали."]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Все уже давно пришли.", "Вс+е уже давно пришли."),
        ("Вы все ошибаетесь.", "Вы вс+е ошибаетесь."),
        ("Все были готовы.", "Вс+е были готовы."),
        ("Все равно пришли.", "Все равно пришли."),
        ("Все еще приходят.", "Все еще приходят."),
        ("Все больше приходят.", "Все больше приходят."),
        ("Все это были мечты.", "Все это были мечты."),
        ("Все внимательно слушали.", "Все внимательно слушали."),
        ("Все студенты пришли.", "Все студенты пришли."),
        ("Все готово.", "Все готово."),
        ("Всё готово.", "Всё готово."),
    ],
)
def test_plural_vse_guard_is_selective(text: str, expected: str) -> None:
    accentizer = FakeAccentizer()
    stresser = RuAccentStresser(accentizer)
    stresser.stress_text(text)
    assert accentizer.calls == [expected]


def test_workdir_can_be_overridden(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "custom"
    monkeypatch.setenv("SCREENSPEECHER_RUACCENT_DIR", str(target))
    assert ruaccent_workdir() == target


def test_workdir_defaults_to_local_app_data(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SCREENSPEECHER_RUACCENT_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert ruaccent_workdir() == tmp_path / "ScreenSpeecher" / "ruaccent"


def test_frozen_workdir_uses_bundled_models(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SCREENSPEECHER_RUACCENT_DIR", raising=False)
    monkeypatch.setattr(stresser_module, "IS_FROZEN", True)
    monkeypatch.setattr(stresser_module, "PROJECT_ROOT", tmp_path)
    bundled = tmp_path / "ruaccent"
    bundled.mkdir()
    assert ruaccent_workdir() == bundled


def test_nested_ruaccent_cache_is_resolved(tmp_path: Path) -> None:
    base = tmp_path / "ruaccent"
    nested = base / "ruaccent--accentuator-v2" / "main"
    (nested / "homograph_small").mkdir(parents=True)
    (nested / "stress_small").mkdir()
    assert _local_ruaccent_root(base, "small") == nested
    assert _local_ruaccent_root(base, "medium") == base


def test_direct_ruaccent_model_root_is_used(tmp_path: Path) -> None:
    base = tmp_path / "ruaccent"
    (base / "homograph_small").mkdir(parents=True)
    (base / "stress_small").mkdir()
    assert _local_ruaccent_root(base, "small") == base
