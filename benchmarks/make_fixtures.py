"""Generate deterministic fixtures for ScreenSpeecher benchmarks and tests.

The script writes only synthetic images/text (no user screenshots) and is safe
to commit. Usage::

    python benchmarks/make_fixtures.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import random
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

BENCH_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = BENCH_DIR / "fixtures"
LOGGER_NAME = "make_fixtures"


VOCAB: Sequence[str] = (
    "цена", "рубль", "доставка", "заказ", "товар", "магазин", "скидка",
    "оплата", "карта", "срок", "день", "неделя", "месяц", "год", "время",
    "работа", "экран", "текст", "слово", "цифра", "пользователь", "система",
    "программа", "окно", "кнопка", "мышь", "клавиатура", "файл", "папка",
    "путь", "размер", "вес", "рост", "стоимость", "качество", "скорость",
    "память", "диск", "сеть", "интернет", "сервер", "клиент", "запрос",
    "ответ", "ошибка", "журнал", "настройка", "режим", "запуск", "модель",
    "голос", "звук", "речь", "язык", "русский", "английский", "номер",
    "дата", "адрес", "город", "улица", "дом", "квартира", "телефон",
    "почта", "сайт", "страница", "ссылка", "фото", "картинка", "цвет",
    "свет", "товар", "клиент", "оплата", "доставка", "заказ", "цена",
)

UNKNOWN_WORDS: Sequence[str] = (
    "квамп", "трюсень", "флорг", "дзинька", "пшех", "мраг", "сюнь",
    "блыск", "гворт", "цряп", "мшык", "вздрык", "кнобель", "фрынч",
    "шелоб", "дрюн", "хмырьк", "щвонк", "плюндр", "гвынь",
)

PROCESSED_PHRASES: Sequence[str] = (
    "Ц+ена сто пятьдес+ят рубл+ей.",
    "Дост+авка беспл+атна.",
    "Заказ+ы приним+аются до пятн+ицы.",
    "Оплат+а карт+ой или нал+ичными.",
    "Тов+ар в нал+ичии на складе.",
    "Пров+ерьте адрес дост+авки.",
)

CONTROL_TEXTS: Sequence[str] = (
    "Цена 150 рублей, скидка 20% до 31.12.2026. Доставка 2-3 дня.",
    "ИНТЕРНЕТ МАГАЗИН: заказ № 42, вес 2,5 кг, рост 1.75 м.",
    "Hello world! Это тест распознавания и озвучивания текста.",
)


def setup_logging() -> Tuple[logging.Logger, Path]:
    """Configure console + file logging outside the git working tree."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log_dir = Path(os.environ.get("TEMP") or tempfile.gettempdir()) / "ScreenSpeecher-bench"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"fixtures-{stamp}.log"
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)-8s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(console)
    logger.addHandler(file_handler)
    logger.propagate = False
    return logger, log_path


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    names = ["arialbd.ttf", "segoeuib.ttf"] if bold else ["arial.ttf", "segoeui.ttf"]
    for name in names:
        candidate = windir / "Fonts" / name
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()  # pragma: no cover - non-Windows fallback


def _save_png(image: Image.Image, path: Path, logger: logging.Logger) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)
    logger.info("written %s (%dx%d, %d bytes)", path.name, image.width, image.height, path.stat().st_size)


def make_ocr_image(path: Path, logger: logging.Logger) -> None:
    image = Image.new("RGB", (1000, 260), "white")
    draw = ImageDraw.Draw(image)
    lines = (
        ("Цена 150 рублей за 2,5 кг", 34, True),
        ("Скидка действует до 31.12.2026", 30, False),
        ("Hello world: OCR test 2026", 30, False),
        ("Total price 1500 rubles", 30, False),
    )
    y = 16
    for text, size, bold in lines:
        draw.text((28, y), text, fill=(20, 20, 20), font=_font(size, bold))
        y += 60
    draw.rectangle((4, 4, 995, 255), outline=(120, 120, 120), width=2)
    _save_png(image, path, logger)


def _draw_panel(width: int, height: int, seed: int) -> Image.Image:
    rng = random.Random(seed)
    image = Image.new("RGB", (width, height), (248, 249, 250))
    draw = ImageDraw.Draw(image)
    header_h = max(14, height // 10)
    draw.rectangle((0, 0, width, header_h), fill=(32, 74, 135))
    title_size = max(8, min(24, height // 14))
    draw.text((max(4, width // 40), max(2, header_h // 5)), "ScreenSpeecher benchmark",
              fill="white", font=_font(title_size, True))
    body_size = max(8, min(22, height // 34))
    line_h = body_size + max(4, body_size // 3)
    margin_x = max(6, width // 30)
    margin_y = header_h + max(4, height // 40)
    usable = max(1, (height - margin_y - 4) // line_h)
    lines = (
        "Цена 150 рублей за 2,5 кг, скидка 20%.",
        "Hello world: OCR benchmark 2026.",
        "Доставка 2-3 дня, оплата картой.",
        "Total price 1500 rubles, order 42.",
        "Пользователь открыл настройки программы.",
        "Please check the log file and retry.",
        "Срок действия предложения ограничен.",
        "The quick brown fox jumps over the dog.",
        "Вес 2,5 кг, рост 1.75 м, номер 42.",
        "Файл сохранён в папку результатов.",
        "Quality and speed must stay balanced.",
        "Журнал ошибок находится в профиле.",
    )
    for row in range(int(usable)):
        text = lines[(row + rng.randrange(0, 2)) % len(lines)]
        y = margin_y + row * line_h
        draw.text((margin_x, y), text, fill=(25, 25, 25), font=_font(body_size))
    # A couple of UI-like shapes make the image less uniform.
    bar_y = height - max(6, height // 20)
    draw.rectangle((margin_x, bar_y, width - margin_x, bar_y + max(3, height // 80)), fill=(180, 186, 194))
    return image


def make_sr_images(out_dir: Path, logger: logging.Logger) -> None:
    for width, height in ((320, 180), (640, 360), (1280, 720)):
        image = _draw_panel(width, height, seed=width + height)
        _save_png(image, out_dir / f"sr_{width}x{height}.png", logger)


def make_capture_image(out_dir: Path, logger: logging.Logger) -> None:
    """Typical 800x500 screenshot-like panel with about 100 words."""
    words = [w for w in VOCAB]
    rng = random.Random(20261228)
    lines: List[str] = []
    line: List[str] = []
    for index in range(100):
        word = rng.choice(words)
        if index % 10 == 0:
            word = word.capitalize()
        line.append(word)
        if index % 10 == 3 or index % 10 == 7:
            line[-1] += ","
        if index % 10 == 9:
            line[-1] += "."
            lines.append(" ".join(line))
            line = []
    if line:
        lines.append(" ".join(line))
    # Build a readable 800x500 page with a header.
    image = Image.new("RGB", (800, 500), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 800, 52), fill=(236, 239, 244))
    draw.text((20, 10), "ScreenSpeecher — типичный фрагмент 800x500", fill=(20, 20, 20),
              font=_font(23, True))
    y = 71
    # Wrap lines to the page width.
    body_font = _font(18)
    output_lines: List[str] = []
    current = ""
    for word in " ".join(lines).split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=body_font) <= 744:
            current = trial
        else:
            output_lines.append(current)
            current = word
    if current:
        output_lines.append(current)
    for row in output_lines[:13]:
        draw.text((24, y), row, fill=(20, 20, 20), font=body_font)
        y += 31
    _save_png(image, out_dir / "capture_800x500.png", logger)


def make_text_fixture(word_count: int, seed: int) -> str:
    rng = random.Random(seed)
    words: List[str] = []
    index = 0
    while len(words) < word_count:
        sentence: List[str] = []
        for offset in range(10):
            if len(words) >= word_count:
                break
            if index % 5 == 4:
                word = rng.choice(UNKNOWN_WORDS)
            else:
                word = rng.choice(VOCAB)
            if offset == 0:
                word = word.capitalize()
            if offset == 3 or offset == 7:
                word += ","
            if offset == 9:
                word += "."
            sentence.append(word)
            index += 1
        words.extend(sentence)
        if len(words) % 50 == 0:
            words.append("\n")
    return " ".join(words).replace(" \n ", "\n").strip() + "\n"


def _processed_text(target_chars: int) -> str:
    pieces: List[str] = []
    total = 0
    index = 0
    while total < target_chars:
        phrase = PROCESSED_PHRASES[index % len(PROCESSED_PHRASES)]
        pieces.append(phrase)
        total += len(phrase) + 1
        index += 1
    return " ".join(pieces)


def make_tts_texts() -> Tuple[str, str, str]:
    short = " ".join(PROCESSED_PHRASES[:1]) + " ..."
    # Silero TTS v4 rejects a single call with too many symbols (roughly above
    # 900 characters of Russian text), so the baseline fixture stays safely
    # inside one-call limits.  tts_1000.txt is for the chunked pipeline.
    return short, _processed_text(600), _processed_text(1000)


def _write_text(path: Path, text: str, logger: logging.Logger) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    logger.info("written %s (%d chars, %d words)", path.name, len(text), len(text.split()))


def build(out_dir: Path, logger: logging.Logger) -> Dict[str, object]:
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    logger.info("== stage 1/5: OCR fixture ==")
    make_ocr_image(out_dir / "ocr_1000x260.png", logger)

    logger.info("== stage 2/5: upscale fixtures ==")
    make_sr_images(out_dir, logger)

    logger.info("== stage 3/5: typical capture fixture ==")
    make_capture_image(out_dir, logger)

    logger.info("== stage 4/5: text fixtures ==")
    for word_count in (100, 500, 1000):
        text = make_text_fixture(word_count, seed=word_count)
        _write_text(out_dir / f"text_{word_count}.txt", text, logger)
        unknown = sum(1 for word in text.replace("\n", " ").split()
                      if word.strip(".,!?").lower() in UNKNOWN_WORDS)
        logger.info("text_%d.txt: unknown words = %d", word_count, unknown)

    logger.info("== stage 5/5: TTS/control fixtures ==")
    short, long_text, long_1000_text = make_tts_texts()
    _write_text(out_dir / "tts_short.txt", short + "\n", logger)
    _write_text(out_dir / "tts_long.txt", long_text + "\n", logger)
    _write_text(out_dir / "tts_1000.txt", long_1000_text + "\n", logger)
    for index, text in enumerate(CONTROL_TEXTS, start=1):
        _write_text(out_dir / f"control_{index}.txt", text + "\n", logger)

    metadata = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "images": {
            "ocr_1000x260.png": [1000, 260],
            "capture_800x500.png": [800, 500],
            "sr_320x180.png": [320, 180],
            "sr_640x360.png": [640, 360],
            "sr_1280x720.png": [1280, 720],
        },
        "texts": {
            f"text_{n}.txt": n for n in (100, 500, 1000)
        },
        "unknown_word_ratio": 0.2,
        "tts": {
            "tts_long.txt": "long single-call baseline (~600 chars), fits Silero v4",
            "tts_1000.txt": "1000+ chars for the chunked pipeline",
        },
        "notes": "Synthetic data only; no user screenshots or personal text.",
    }
    meta_path = out_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    logger.info("written %s", meta_path.name)
    return metadata


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    logger, log_path = setup_logging()
    logger.info("START make_fixtures.py cwd=%s out=%s log=%s", Path.cwd(), args.out, log_path)
    try:
        started = dt.datetime.now()
        build(args.out, logger)
        elapsed = (dt.datetime.now() - started).total_seconds()
        log_sha = hashlib.sha256(log_path.read_bytes()).hexdigest()
        logger.info("RESULT: OK elapsed=%.1fs dir=%s log=%s sha256_log=%s",
                    elapsed, args.out.resolve(), log_path, log_sha)
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI must report any fixture failure
        logger.exception("RESULT: FAIL: %s: %s", type(exc).__name__, exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
