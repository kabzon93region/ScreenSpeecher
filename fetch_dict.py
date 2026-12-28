"""fetch_dict.py
Скачивает словарь русских слов с GitHub (если отсутствует или в CP1251)
и сохраняет как russian-dict.txt в кодировке UTF-8.
"""

import os
import sys
import urllib.request

RAW_URL = (
    "https://raw.githubusercontent.com/danakt/russian-words/master/russian.txt"
)
DICT_FILENAME = "russian-dict.txt"

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
DICT_PATH = os.path.join(ROOT_DIR, DICT_FILENAME)
TMP_PATH = DICT_PATH + ".download"


def is_utf8(path: str) -> bool:
    """Проверяем, читается ли файл как UTF-8 без ошибок."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            f.read()
        return True
    except UnicodeDecodeError:
        return False


def download_raw(path: str):
    print("Скачивание словаря правописания…", flush=True)
    urllib.request.urlretrieve(RAW_URL, path)


def convert_cp1251_to_utf8(src: str, dst: str):
    with open(src, "r", encoding="windows-1251", errors="ignore") as f_src:
        content = f_src.read()
    with open(dst, "w", encoding="utf-8") as f_dst:
        f_dst.write(content)


def ensure_dict():
    # Если файл отсутствует — скачиваем и конвертируем
    if not os.path.isfile(DICT_PATH):
        download_raw(TMP_PATH)
        convert_cp1251_to_utf8(TMP_PATH, DICT_PATH)
        os.remove(TMP_PATH)
        print("Словарь правописания сохранён как UTF-8", flush=True)
        return

    # Если есть, проверяем кодировку
    if is_utf8(DICT_PATH):
        print("Словарь правописания уже в UTF-8 — ничего делать не нужно.")
        return

    # Не UTF-8 ‑ конвертируем в place
    print("Конвертация существующего словаря правописания CP1251 -> UTF-8…", flush=True)
    convert_cp1251_to_utf8(DICT_PATH, DICT_PATH + ".utf8")
    os.replace(DICT_PATH + ".utf8", DICT_PATH)
    print("Готово.")


if __name__ == "__main__":
    try:
        ensure_dict()
    except Exception as e:
        print(f"Не удалось подготовить словарь: {e}", file=sys.stderr)
        sys.exit(1) 