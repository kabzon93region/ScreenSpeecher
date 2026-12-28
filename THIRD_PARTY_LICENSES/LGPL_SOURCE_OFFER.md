# Компоненты LGPL и исходный код

ScreenSpeecher использует перечисленные ниже библиотеки без изменения их
исходного кода. Для LGPL-компонентов предоставляются тексты лицензий и
исходный код; вы можете заменить библиотеку на изменённую версию и пересобрать
EXE с помощью `build_exe.ps1` из публичного репозитория.

## Компоненты в автономном EXE

| Компонент | Версия | Лицензия | Исходный код |
|---|---|---|---|
| pystray | 0.19.5 | LGPL-3.0-or-later | <https://github.com/moses-palmer/pystray> · <https://pypi.org/project/pystray/0.19.5/> |
| python-bidi | 0.6.12 | LGPL-2.1 | <https://github.com/MeirKriheli/python-bidi> · <https://pypi.org/project/python-bidi/0.6.12/> |
| num2words | 0.5.14 | LGPL-2.1 | <https://github.com/savoirfairelinux/num2words> · <https://pypi.org/project/num2words/0.5.14/> |
| libsndfile (в составе soundfile 0.14.0) | 1.2.2 | LGPL-2.1 | <https://github.com/libsndfile/libsndfile/releases/tag/1.2.2> |

Тексты лицензий этих компонентов лежат в
`python/pystray/COPYING` и `python/pystray/COPYING.LGPL`,
`python/python-bidi/COPYING.LESSER`, `python/num2words/COPYING`,
`python/soundfile/libsndfile-COPYING`.

## Компоненты, которые не входят в EXE

- GEOS 3.14.1 (LGPL-2.1) из пакета `shapely`: исключена из сборки, поскольку
  приложение использует детектор EasyOCR CRAFT, а не DBNet. Исходный код:
  <https://github.com/libgeos/geos/releases/tag/3.14.1>.
- FFmpeg (LGPL-2.1), поставляемый в колесе `opencv-python-headless`:
  DLL `opencv_videoio_ffmpeg*.dll` намеренно исключена из EXE, поскольку
  работа с видео не используется. Исходный код: <https://ffmpeg.org/download.html>.
- ASIO-варианты PortAudio: не входят в EXE; используется только
  `libportaudio64bit.dll` (PortAudio, MIT).

## Где взять исходники

- Полный исходный код ScreenSpeecher: публичный репозиторий
  <https://github.com/kabzon93region/ScreenSpeecher>.
- В GitHub Release вложен архив
  `ScreenSpeecher-0.2.0-LGPL-sources.zip` с исходниками LGPL-компонентов,
  лицензиями и файлами сборки. Если архив недоступен, исходники можно получить
  из указанных выше репозиториев и PyPI либо запросить у автора проекта;
  предложение действительно в течение трёх лет с даты выпуска версии 0.2.0.
- Инструкция по сборке: `build_exe.ps1` в корне репозитория; для замены
  библиотеки установите её изменённую версию в окружение Python и пересоберите
  EXE той же командой.

Этот документ не заменяет тексты лицензий и не является юридической
консультацией; условия конкретных лицензий имеют приоритет.
