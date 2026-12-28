# Уведомление о сторонних компонентах

Проект **ScreenSpeecher** распространяется по лицензии MIT (файл `LICENSE.md`).
Сторонние библиотеки, модели и данные, перечисленные ниже, остаются под своими
лицензиями и **не переходят под MIT** вместе с кодом проекта. Полные тексты
лицензий собраны в каталоге [`THIRD_PARTY_LICENSES`](THIRD_PARTY_LICENSES/README.md).

## Важное ограничение: Silero TTS

В EXE включена модель **Silero TTS `v4_ru`** (`model.pt`). Она
распространяется под **Creative Commons
Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**.

- Требуется указание авторства: **Silero Team**,
  <https://github.com/snakers4/silero-models>.
- Разрешено только **некоммерческое** использование.
- Изменённые материалы модели должны распространяться на тех же условиях
  (ShareAlike).
- Если вы хотите использовать ScreenSpeecher в коммерческой деятельности,
  продавать его, оказывать платные услуги или иным образом извлекать прибыль,
  нужно получить отдельную коммерческую лицензию от Silero Team либо заменить
  модель на модель с подходящей лицензией. MIT-лицензия кода проекта не даёт
  прав на коммерческое использование модели Silero.
- Файл модели не изменялся. Текст лицензии:
  [`THIRD_PARTY_LICENSES/models/Silero-v4_ru-CC-BY-NC-SA-4.0.txt`](THIRD_PARTY_LICENSES/models/Silero-v4_ru-CC-BY-NC-SA-4.0.txt).
  Карточка модели и ссылки — в
  [`THIRD_PARTY_LICENSES/models/ATTRIBUTION.md`](THIRD_PARTY_LICENSES/models/ATTRIBUTION.md).

Это главное ограничение для дальнейшего использования программы. Перед
коммерческим запуском проверьте условия Silero и при необходимости замените
TTS-модель.

## Модели, веса и данные

| Компонент | Версия / источник | Лицензия | Примечание |
|---|---|---|---|
| Silero TTS `v4_ru` | `model.pt`, <https://models.silero.ai/models/tts/ru/v4_ru.pt> | **CC BY-NC-SA 4.0** | Только некоммерческое использование; см. выше. |
| RUAccent `accentuator-v2`, tier `small` | <https://huggingface.co/ruaccent/accentuator-v2> | MIT | Код RUAccent — MIT; модель — MIT по карточке модели. |
| EasyOCR detector `craft_mlt_25k.pth` | <https://github.com/JaidedAI/EasyOCR/releases/download/pre-v1.1.6/craft_mlt_25k.zip> | MIT (CRAFT-pytorch); распространяется EasyOCR | Автор CRAFT — Clova AI Research. |
| EasyOCR recognizer `cyrillic_g2.pth` | <https://github.com/JaidedAI/EasyOCR/releases/download/v1.6.1/cyrillic_g2.zip> | Apache-2.0 (EasyOCR) | Веса из релиза EasyOCR. |
| Real-ESRGAN `RealESRGAN_x4plus_anime_6B.pth` | <https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth> | BSD-3-Clause | Код-порт RRDBNet основан на BasicSR (Apache-2.0). |
| Словарь `russian-dict.txt` | <https://github.com/danakt/russian-words> | MIT | Перекодирован из CP1251 в UTF-8. |

## Python-пакеты в автономном EXE

Версии зафиксированы в `requirements.txt`; тексты лицензий каждого пакета —
в `THIRD_PARTY_LICENSES/python/<имя>/`.

| Пакет | Версия | Лицензия | Пакет | Версия | Лицензия |
|---|---|---|---|---|---|
| cffi | 2.1.1 | MIT-0 | colorama | 0.4.6 | BSD-3-Clause |
| dawg2-python | 0.9.0 | MIT | docopt | 0.6.2 | MIT |
| easyocr | 1.7.2 | Apache-2.0 | filelock | 4.6.1 | MIT |
| flatbuffers | 26.12.11 | Apache-2.0 | fsspec | 2026.9.0 | BSD-3-Clause |
| imageio | 2.39.0 | BSD-2-Clause | jinja2 | 3.1.6 | BSD-3-Clause |
| keyboard | 0.13.5 | MIT | lazy-loader | 0.6 | BSD-3-Clause |
| loguru | 0.8.0 | MIT | markupsafe | 3.0.3 | BSD-3-Clause |
| mpmath | 1.3.0 | BSD-3-Clause | networkx | 3.7 | BSD-3-Clause |
| ninja | 1.13.2 | Apache-2.0 | num2words | 0.5.14 | **LGPL-2.1** |
| numpy | 2.5.5 | BSD-3-Clause и др. (см. файлы) | onnxruntime | 1.32.0 | MIT + ThirdPartyNotices |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 + Third-party | packaging | 24.1 | Apache-2.0 OR BSD-2-Clause |
| pillow | 13.0.0 | MIT-CMU | protobuf | 7.37.1 | BSD-3-Clause |
| psutil | 7.2.2 | BSD-3-Clause | pyclipper | 1.4.0 | MIT |
| pycparser | 3.12 | BSD-3-Clause | pymorphy3 | 2.0.6 | MIT |
| pymorphy3-dicts-ru | 2.4.417150.4580142 | MIT | pystray | 0.19.5 | **LGPL-3.0-or-later** |
| python-bidi | 0.6.12 | **LGPL-2.1** | pyyaml | 6.0.5 | MIT |
| razdel | 0.5.0 | MIT | ruaccent | 2.0.0 | MIT |
| scikit-image | 0.26.0 | BSD-3-Clause | scipy | 1.18.1 | BSD-3-Clause и др. (см. файлы) |
| setuptools | 78.1.0 | MIT | shapely | 2.2.0 | BSD-3-Clause; GEOS не входит в EXE |
| six | 1.17.0 | MIT | sounddevice | 0.5.6 | MIT + PortAudio (MIT) |
| soundfile | 0.14.0 | BSD-3-Clause | sympy | 1.14.0 | BSD-3-Clause |
| tifffile | 2026.12.12 | BSD-3-Clause | torch | 2.16.0+cpu | BSD-3-Clause и др. (см. файлы) |
| torchvision | 0.29.2+cpu | BSD-3-Clause | typing-extensions | 4.16.0 | PSF-2.0 |
| win32-setctime | 1.2.1 | MIT | | | |

Тестовые зависимости (в EXE не входят, лицензии включены для полноты):
`pytest` 9.2.0 (MIT), `iniconfig` 2.3.1 (MIT), `pluggy` 1.7.0 (MIT),
`pygments` 2.21.1 (BSD-2-Clause).

### Компоненты LGPL

- `pystray` 0.19.5 — LGPL-3.0-or-later;
- `num2words` 0.5.14 — LGPL-2.1;
- `python-bidi` 0.6.12 — LGPL-2.1;
- `libsndfile` 1.2.2 (входит в `soundfile` 0.14.0) — LGPL-2.1.

Библиотеки используются без изменений. Их исходный код, способ замены и
пересборки описан в
[`THIRD_PARTY_LICENSES/LGPL_SOURCE_OFFER.md`](THIRD_PARTY_LICENSES/LGPL_SOURCE_OFFER.md).
GEOS (LGPL-2.1) из `shapely` и DLL FFmpeg из `opencv-python-headless`
намеренно исключены из EXE (они не нужны приложению); подробности там же.

## Среда выполнения и сборка

- **Python 3.13** — PSF-2.0 и дополнительные лицензии; текст в
  `THIRD_PARTY_LICENSES/python-runtime/Python-3.13-LICENSE.txt`.
- **Tcl/Tk 8.6** — лицензии в
  `THIRD_PARTY_LICENSES/python-runtime/tcl-license.terms` и
  `tk-license.terms`.
- **PyInstaller 6.22.3** — GPL-2.0 с исключением для загрузчика (bootloader
  exception). Загрузчик входит в EXE, а runtime-хуки — под Apache-2.0. Тексты:
  `THIRD_PARTY_LICENSES/build/PyInstaller-COPYING.txt` и
  `THIRD_PARTY_LICENSES/build/Apache-2.0.txt`. Исключение для загрузчика
  разрешает распространять собранные приложения на выбранных условиях; на код
  ScreenSpeecher GPL не переносится.
- **PortAudio** — MIT (DLL `libportaudio64bit.dll`), текст в
  `THIRD_PARTY_LICENSES/python/sounddevice/PortAudio-LICENSE.txt`.
- **OpenCV** — Apache-2.0; третий сторонний код перечислен в
  `THIRD_PARTY_LICENSES/python/opencv-python-headless/LICENSE-3RD-PARTY.txt`.
- **ONNX Runtime** — MIT; уведомления сторонних компонентов — в
  `THIRD_PARTY_LICENSES/python/onnxruntime/ThirdPartyNotices.txt`.
- **PyTorch, NumPy, SciPy, scikit-image** содержат встроенные сторонние
  библиотеки; их уведомления включены в соответствующие файлы
  `LICENSE*` в `THIRD_PARTY_LICENSES/python/`.

## Где лежат полные тексты

- [`THIRD_PARTY_LICENSES/README.md`](THIRD_PARTY_LICENSES/README.md) — описание
  структуры каталога.
- [`THIRD_PARTY_LICENSES/models/ATTRIBUTION.md`](THIRD_PARTY_LICENSES/models/ATTRIBUTION.md) —
  атрибуция моделей и данных.
- [`THIRD_PARTY_LICENSES/LGPL_SOURCE_OFFER.md`](THIRD_PARTY_LICENSES/LGPL_SOURCE_OFFER.md) —
  исходники LGPL-компонентов и порядок пересборки.

Все товарные знаки и названия принадлежат их владельцам. Этот документ
составлен по фактическому составу зависимостей и не является юридическим
заключением.
