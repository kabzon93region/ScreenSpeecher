# Атрибуция моделей и данных

Здесь перечислены модели и наборы данных, которые программа использует или
может скачать во время работы. Файлы моделей не входят в Git-репозиторий (они
исключены в `.gitignore`), но входят в автономный EXE из GitHub Release.

## Silero TTS, модель `v4_ru` (`model.pt`)

- Автор: Silero Team, проект Silero Models.
- Источник: <https://github.com/snakers4/silero-models>, файл модели:
  <https://models.silero.ai/models/tts/ru/v4_ru.pt>.
- Лицензия: **Creative Commons Attribution-NonCommercial-ShareAlike 4.0
  International (CC BY-NC-SA 4.0)**. Полный текст:
  [`Silero-v4_ru-CC-BY-NC-SA-4.0.txt`](Silero-v4_ru-CC-BY-NC-SA-4.0.txt).
  Текст лицензии взят из файла `LICENSE` основного репозитория Silero.
- Изменения: файл модели не изменялся.
- **Ограничение:** только некоммерческое использование. Для коммерческого
  использования нужна отдельная лицензия от Silero Team или замена модели.
  Подробнее — в корневом `NOTICE.md`.
- При использовании модели требуется указывать авторство Silero Team, ссылку
  на лицензию и на источник; производные материалы модели распространяются на
  условиях ShareAlike (CC BY-NC-SA 4.0).

## RUAccent, модель `accentuator-v2` (tier `small`)

- Автор: RUAccent / Den4ikAI.
- Исходный код: <https://github.com/Den4ikAI/ruaccent> (MIT).
- Веса модели: <https://huggingface.co/ruaccent/accentuator-v2>.
- Лицензия: MIT (указана в карточке модели на Hugging Face). Текст:
  [`RUAccent-MIT-LICENSE.txt`](RUAccent-MIT-LICENSE.txt); карточка модели
  сохранена в [`RUAccent-accentuator-v2-MODEL-CARD.md`](RUAccent-accentuator-v2-MODEL-CARD.md).
- Используются каталоги `homograph_small` и `stress_small` из ревизии `main`;
  файлы не изменялись.

## EasyOCR и веса распознавания

- EasyOCR, версия 1.7.2: <https://github.com/JaidedAI/EasyOCR>, лицензия
  Apache License 2.0, текст в
  [`EasyOCR-models-LICENSE.txt`](EasyOCR-models-LICENSE.txt) и
  [`../python/easyocr/LICENSE`](../python/easyocr/LICENSE).
- Детектор `craft_mlt_25k.pth`: дистрибутив EasyOCR (release pre-v1.1.6,
  <https://github.com/JaidedAI/EasyOCR/releases/download/pre-v1.1.6/craft_mlt_25k.zip>),
  основан на CRAFT (<https://github.com/clovaai/CRAFT-pytorch>), лицензия MIT,
  текст в [`CRAFT-pytorch-LICENSE.txt`](CRAFT-pytorch-LICENSE.txt).
- Распознаватель `cyrillic_g2.pth`: дистрибутив EasyOCR (release v1.6.1,
  <https://github.com/JaidedAI/EasyOCR/releases/download/v1.6.1/cyrillic_g2.zip>).
  Веса распространяются проектом EasyOCR; условия проекта — Apache-2.0.
- Файлы весов не изменялись.

## Real-ESRGAN (`RealESRGAN_x4plus_anime_6B.pth`)

- Автор: Xintao Wang и участники Real-ESRGAN.
- Источник: <https://github.com/xinntao/Real-ESRGAN>; файл весов:
  <https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth>.
- Лицензия: BSD 3-Clause, текст в
  [`Real-ESRGAN-LICENSE.txt`](Real-ESRGAN-LICENSE.txt).
- В программе используется собственный минимальный порт архитектуры RRDBNet
  (см. `screenspeecher/esrgan.py`); архитектура RRDBNet взята из BasicSR
  (<https://github.com/XPixelGroup/BasicSR>), лицензия Apache-2.0, текст в
  [`BasicSR-LICENSE.txt`](BasicSR-LICENSE.txt).
- Файл весов не изменялся.

## Словарь русских слов (`russian-dict.txt`)

- Источник: <https://github.com/danakt/russian-words> (файл `russian.txt`).
- Лицензия: MIT, текст в
  [`russian-words-LICENSE.txt`](russian-words-LICENSE.txt).
- Изменение: исходный файл перекодирован из CP1251 в UTF-8 и сохраняется по
  одному слову в строке; смысловое содержимое словаря не менялось.

## Python и Tcl/Tk

- Python 3.13: <https://www.python.org/>, лицензия PSF-2.0 и дополнительные
  лицензии; текст в
  [`../python-runtime/Python-3.13-LICENSE.txt`](../python-runtime/Python-3.13-LICENSE.txt).
- Tcl/Tk: <https://www.tcl.tk/>, лицензии в
  [`../python-runtime/tcl-license.terms`](../python-runtime/tcl-license.terms) и
  [`../python-runtime/tk-license.terms`](../python-runtime/tk-license.terms).
