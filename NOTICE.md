# Уведомление о сторонних компонентах

Данный проект "ScreenSpeecher" использует следующие сторонние библиотеки и компоненты, которые распространяются под своими собственными лицензиями.

---

**1. pyautogui**
*   **Лицензия**: BSD 3-Clause "New" or "Revised" License
*   **Ссылка на лицензию**: [https://github.com/asweigart/pyautogui/blob/master/LICENSE.txt](https://github.com/asweigart/pyautogui/blob/master/LICENSE.txt)
*   **Требования**: Требуется сохранение уведомлений об авторских правах и текста лицензии.

---

**2. easyocr**
*   **Лицензия**: Apache License 2.0
*   **Ссылка на лицензию**: [https://github.com/JaidedAI/EasyOCR/blob/master/LICENSE](https://github.com/JaidedAI/EasyOCR/blob/master/LICENSE)
*   **Требования**: Требуется сохранение уведомлений об авторских правах, лицензии и, применимых, файлов `NOTICE`.

---

**3. soundfile**
*   **Лицензия**: BSD 3-Clause "New" or "Revised" License
*   **Ссылка на лицензию**: [https://github.com/bastibe/python-soundfile/blob/master/LICENSE.rst](https://github.com/bastibe/python-soundfile/blob/master/LICENSE.rst)
*   **Требования**: Требуется сохранение уведомлений об авторских правах и текста лицензии.

---

**4. torch (PyTorch)**
*   **Лицензия**: Apache License 2.0
*   **Ссылка на лицензию**: [https://github.com/pytorch/pytorch/blob/master/LICENSE](https://github.com/pytorch/pytorch/blob/master/LICENSE)
*   **Требования**: Требуется сохранение уведомлений об авторских правах, лицензии и, применимых, файлов `NOTICE`.

---

**5. Pillow**
*   **Лицензия**: MIT-CMU License (вариант MIT)
*   **Ссылка на лицензию**: [https://github.com/python-pillow/Pillow/blob/main/LICENSE](https://github.com/python-pillow/Pillow/blob/main/LICENSE)
*   **Требования**: Требует включения уведомления об авторских правах и разрешения.

---

**6. loguru**
*   **Лицензия**: MIT License
*   **Ссылка на лицензию**: [https://github.com/Delgan/loguru/blob/master/LICENSE](https://github.com/Delgan/loguru/blob/master/LICENSE)
*   **Требования**: Требует включения уведомления об авторских правах и разрешения.

---

**7. num2words**
*   **Лицензия**: GNU Lesser General Public License v2.1 (LGPL-2.1)
*   **Ссылка на лицензию**: [https://github.com/savoirfairelinux/num2words/blob/master/COPYING](https://github.com/savoirfairelinux/num2words/blob/master/COPYING)
*   **Требования**: Если вы не вносили изменения в саму библиотеку `num2words`, то вам достаточно включить уведомление о ее использовании и лицензии LGPL-2.1 в ваш проект. Если же вы модифицировали `num2words`, то вам нужно распространять эти модификации под LGPL-2.1.

---

**8. sounddevice**
*   **Лицензия**: MIT License
*   **Ссылка на лицензию**: [https://github.com/spatialaudio/python-sounddevice/blob/master/LICENSE](https://github.com/spatialaudio/python-sounddevice/blob/master/LICENSE)
*   **Требования**: Требует включения уведомления об авторских правах и разрешения.

---

**9. RUAccent и модель ruaccent/accentuator-v2**
*   **Лицензия**: MIT License (пакет и метаданные модели на Hugging Face)
*   **Ссылка на лицензию**: [https://github.com/Den4ikAI/ruaccent/blob/master/LICENSE](https://github.com/Den4ikAI/ruaccent/blob/master/LICENSE)
*   **Модель**: [https://huggingface.co/ruaccent/accentuator-v2](https://huggingface.co/ruaccent/accentuator-v2)
*   **Требования**: Требует сохранения уведомления об авторских правах и разрешения.
*   **Примечание**: заменил прежний `russian-text-stresser`; устанавливается версия 2.0.0.

---

**10. opencv-python-headless**
*   **Лицензия**: MIT License (для пакета) и Apache 2.0 License (для самой библиотеки OpenCV)
*   **Ссылка на лицензию**: [https://github.com/opencv/opencv/blob/master/LICENSE](https://github.com/opencv/opencv/blob/master/LICENSE) (для OpenCV)
*   **Требования**: Требует сохранения уведомлений об авторских правах и лицензии.

---

**11. numpy**
*   **Лицензия**: BSD 3-Clause "New" or "Revised" License
*   **Ссылка на лицензию**: [https://github.com/numpy/numpy/blob/main/LICENSE.txt](https://github.com/numpy/numpy/blob/main/LICENSE.txt)
*   **Требования**: Требует сохранения уведомлений об авторских правах и текста лицензии.

---

**12. Real-ESRGAN (код апскейлера)**
*   **Лицензия**: BSD 3-Clause "New" or "Revised" License
*   **Ссылка на лицензию**: [https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE](https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE)
*   **Требования**: Требует сохранения уведомлений об авторских правах и текста лицензии.
*   **Примечание**: пакеты `realesrgan` и `basicsr` больше не устанавливаются; их заменил минимальный порт RRDBNet/RealESRGAN в `screenspeecher/esrgan.py`. Текст лицензии лежит в `screenspeecher/ESRGAN_LICENSE.txt`.

---

**13. BasicSR (архитектура RRDBNet)**
*   **Лицензия**: Apache License 2.0
*   **Ссылка на лицензию**: [https://github.com/XPixelGroup/BasicSR/blob/master/LICENSE](https://github.com/XPixelGroup/BasicSR/blob/master/LICENSE)
*   **Требования**: Требует сохранения уведомлений об авторских правах, лицензии и, применимых, файлов `NOTICE`.
*   **Примечание**: пакет больше не устанавливается; архитектура RRDBNet используется в порте апскейлера.

---

**14. keyboard**
*   **Лицензия**: MIT License
*   **Ссылка на лицензию**: [https://github.com/boppreh/keyboard/blob/master/LICENSE.txt](https://github.com/boppreh/keyboard/blob/master/LICENSE.txt)
*   **Требования**: Требует включения уведомления об авторских правах и разрешения.

---

**15. Silero TTS models**
*   **Лицензия**: Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)
*   **Ссылка на лицензию**: [https://github.com/snakers4/silero-models/wiki/Licensing-and-Tiers](https://github.com/snakers4/silero-models/wiki/Licensing-and-Tiers)
*   **Важное примечание**: Эта лицензия **запрещает коммерческое использование** модели. Вы можете использовать, изменять и распространять модель, но только для некоммерческих целей. В любом случае требуется указание авторства. Если вы планируете коммерческое использование проекта, вам потребуется получить коммерческую лицензию от авторов Silero или использовать другую TTS модель с более разрешительной лицензией.

---

**16. onnxruntime**
*   **Лицензия**: MIT License
*   **Ссылка на лицензию**: [https://github.com/microsoft/onnxruntime/blob/main/LICENSE](https://github.com/microsoft/onnxruntime/blob/main/LICENSE)
*   **Требования**: Требует сохранения уведомления об авторских правах и разрешения.

---

**17. pymorphy3 и pymorphy3-dicts-ru**
*   **Лицензия**: MIT License
*   **Ссылки на лицензии**: [https://github.com/no-plagiarism/pymorphy3/blob/master/LICENSE.txt](https://github.com/no-plagiarism/pymorphy3/blob/master/LICENSE.txt), [https://github.com/no-plagiarism/pymorphy3-dicts](https://github.com/no-plagiarism/pymorphy3-dicts)
*   **Требования**: Требует сохранения уведомления об авторских правах и разрешения.
*   **Примечание**: используется только для защиты от ложного превращения «все» в «всё» перед глаголом; расстановку ударений выполняет RUAccent.

---

**18. razdel**
*   **Лицензия**: MIT License
*   **Ссылка на лицензию**: [https://github.com/natasha/razdel/blob/master/LICENSE](https://github.com/natasha/razdel/blob/master/LICENSE)
*   **Требования**: Требует сохранения уведомления об авторских правах и разрешения.