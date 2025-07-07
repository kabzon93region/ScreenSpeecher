import tkinter as tk
import pyautogui
import easyocr
import soundfile as sf
import torch
import os
import time
import keyboard
from PIL import Image, ImageTk
from loguru import logger as logging
from num2words import num2words  # Импортируем библиотеку для преобразования цифр
import re
import tkinter.messagebox as messagebox
import sounddevice as sd
from russian_text_stresser.text_stresser import RussianTextStresser
import difflib
import datetime
import shutil
import sys
import cv2
import numpy as np
from PIL import ImageEnhance, ImageOps, ImageFilter
import warnings

warnings.filterwarnings(
    "ignore",
    message="The torchvision.transforms.functional_tensor module is deprecated",
    category=UserWarning,
)

# Настройка loguru: уберём стандартный хендлер и добавим цветной формат
logging.remove()
logging.add(sys.stderr,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
            level="INFO",
            colorize=True)

# --- КОНСТАНТЫ ПРИЛОЖЕНИЯ ---
DICT_FILENAME = 'russian-dict.txt'
TTS_MODEL_FILENAME = 'model.pt'
REALESRGAN_WEIGHTS_FILENAME = 'RealESRGAN_x4plus_anime_6B.pth'

# URL-ы для скачивания моделей/установщиков
SILERO_TTS_MODEL_URL = 'https://models.silero.ai/models/tts/ru/v4_ru.pt'
REALESRGAN_WEIGHTS_URL = 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth'
PYTHON_INSTALLER_URL = 'https://www.python.org/ftp/python/3.10.11/python-3.10.11-amd64.exe'
GIT_INSTALLER_URL = 'https://github.com/git-for-windows/git/releases/download/v2.41.0.windows.1/Git-2.41.0-64-bit.exe'

# EasyOCR параметры
EASYOCR_LANGS = ['ru', 'en']
EASYOCR_DETECTOR = 'dbnet'
EASYOCR_RECOGNIZER = 'standard'

# Silero TTS параметры
TTS_SPEAKER = 'kseniya'
TTS_SAMPLE_RATE = 48000

# RealESRGAN параметры
REALESRGAN_SCALE = 4
REALESRGAN_NUM_BLOCK = 6
REALESRGAN_NUM_FEAT = 64
REALESRGAN_NUM_GROW_CH = 32
REALESRGAN_CONTRAST_ENHANCE_FACTOR = 1.3
REALESRGAN_GAUSSIAN_BLUR_RADIUS = 0.6

# --- КОНЕЦ КОНСТАНТ ---

# Загружаем модель один раз (это может занять несколько секунд)
stresser = RussianTextStresser()

# Загрузка словаря русских слов (в нижнем регистре)
DICT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), DICT_FILENAME)
if os.path.isfile(DICT_PATH):
    with open(DICT_PATH, 'r', encoding='utf-8') as f:
        DICT_WORDS = {w.strip().lower() for w in f if w.strip()}
else:
    logging.warning(f'Файл словаря {DICT_FILENAME} не найден, коррекция слов отключена.')
    DICT_WORDS = set()

RUS_LETTERS_PATTERN = re.compile(r'[А-Яа-яЁё]+')
LATIN_OR_DIGIT_RE = re.compile(r'[A-Za-z0-9]')

groups = [
    set('ийнмпл'),   # 1
    set('осеёэф'),   # 2
    set('взэ'),      # 3
    set('шщ'),       # 4
    set('ьъ'),       # 5
    set('бв'),       # 6
    set('хж'),       # пара х-ж
]
char_to_group = {c: g for g in groups for c in g}

def _correct_word(word: str) -> str:
    """Коррекция слова по словарю.

    Алгоритм:
    1. Если слово содержит латиницу/цифры – возвращаем как есть.
    2. Если слово полностью в UPPERCASE – переводим в lower для проверки,
       после коррекции возвращаем в uppercase.
       (например «ОСЬ» → «ось», «ВОТТВОЙ» → «ВОТ ТВОЙ»).
    3. Если слово Title-case (первая буква заглавная) – пропускаем коррекцию,
       чтобы не портить имена собственные.
    4. Пытаемся найти точное совпадение, групповые замены, fuzzy-match,
       разделение слитных слов.
    """

    if not DICT_WORDS:
        return word

    if LATIN_OR_DIGIT_RE.search(word):
        return word

    orig_upper = word.isupper()

    # Пропускаем Title-case слова (НоНЕ all caps)
    if word[0].isupper() and not orig_upper:
        return word

    w = word.lower() if orig_upper else word.lower()

    if w in DICT_WORDS:
        return w.upper() if orig_upper else w

    for idx, ch in enumerate(w):
        if ch in char_to_group:
            for alt in char_to_group[ch]:
                if alt == ch:
                    continue
                candidate = w[:idx] + alt + w[idx+1:]
                if candidate in DICT_WORDS:
                    return candidate.upper() if orig_upper else candidate

    # Fuzzy match с помощью difflib
    close = difflib.get_close_matches(w, DICT_WORDS, n=1, cutoff=0.85)
    if close:
        candidate = close[0]
        return candidate.upper() if orig_upper else candidate

    # 7. Попытка разделить слитное слово на два словарных
    if len(w) > 5:  # минимальная длина для экономии времени
        for i in range(2, len(w) - 1):
            left, right = w[:i], w[i:]
            if left in DICT_WORDS and right in DICT_WORDS:
                result = f"{left} {right}"
                return " ".join(part.upper() for part in result.split()) if orig_upper else result
    return word.upper() if orig_upper else word


def correct_text_via_dict(text: str) -> str:
    """Применить корректировку к каждому русскому слову в тексте."""
    if not DICT_WORDS:
        return text

    def repl(m):
        return _correct_word(m.group(0))

    return RUS_LETTERS_PATTERN.sub(repl, text)

def add_stress_plus(text):
    stressed = stresser.stress_text(text)
    # Заменяем ударную гласную с акутом (Ю́) на +Ю
    stressed = re.sub(r"([АЕЁИОУЫЭЮЯаеёиоуыэюя])́", r"+\1", stressed)
    stressed = stressed.replace("́", "")
    return stressed

def fix_endings(text):
    # Если текст не заканчивается знаком препинания — добавим точку
    if not re.search(r'[.!?…]$', text.strip()):
        text += '.'
    return text

def prepare_text_for_tts(text):
    """Подготовка текста для Silero TTS.
    1. Гарантируем, что текст заканчивается знаком препинания.
    2. После каждого окончания предложения вставляем символ многоточия (…).
    3. Перед дефисом, окружённым пробелами, вставляем многоточие.
    4. Между абзацами (двойной перевод строки) вставляем два многоточия через пробел.
    5. Финальное многоточие
    """

    # 1. Завершающий знак препинания
    if not re.search(r'[.!?…]$', text.strip()):
        text = text.rstrip() + '.'

    # 2. Многоточие в конце предложения
    text = re.sub(r'([!:?…])\s+', r'… ', text)
    text = re.sub(r'([.])\s+', r'. … ', text)

    # 3. Многоточие перед дефисом, окружённым пробелами
    text = re.sub(r'\s-\s', ' … - ', text)
    text = re.sub(r'\s—\s', ' … — ', text)

    # 4. Два многоточия между абзацами
    text = re.sub(r'\n\s*\n', '\n … … \n', text)

    # 5. Финальное многоточие
    text = text.rstrip()
    if not text.endswith(' … '):
        # убираем возможные точки/многоточия в конце, затем добавляем
        text = re.sub(r'[\.…]*$', '', text).rstrip() + ' … '

    return text

def preprocess_universal(pil_img: Image.Image) -> Image.Image:
    """Апскейл через RealESRGAN (x4) + дополнительно x2 Lanczos, контраст, Gaussian blur.
    Логирует время работы RealESRGAN.
    """
    try:
        from realesrgan import RealESRGANer
        from basicsr.archs.rrdbnet_arch import RRDBNet  # noqa: WPS433 – из сторонней библиотеки
    except ImportError:
        logging.error("realesrgan или basicsr не установлены. Апскейл отключён.")
        return pil_img

    # --- кэшируем загруженную модель и веса ---
    global _realesrgan_model  # type: ignore
    if '_realesrgan_model' not in globals():
        _realesrgan_model = None  # type: ignore

    if _realesrgan_model is None:
        # Проверяем наличие весов
        weights_fname = REALESRGAN_WEIGHTS_FILENAME
        weights_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), weights_fname)
        if not os.path.isfile(weights_path):
            try:
                logging.info("Скачивание весов RealESRGAN…")
                torch.hub.download_url_to_file(
                    REALESRGAN_WEIGHTS_URL,
                    weights_path
                )
                logging.info("Веса RealESRGAN сохранены: %s", weights_path)
            except Exception as e:
                logging.error(f"Не удалось скачать веса RealESRGAN: {e}")
                return pil_img
        device = torch.device('cpu')
        try:
            # Создаём архитектуру, соответствующую anime-6B (6 блоков)
            model_arch = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=REALESRGAN_NUM_FEAT,
                                 num_block=REALESRGAN_NUM_BLOCK, num_grow_ch=REALESRGAN_NUM_GROW_CH, scale=REALESRGAN_SCALE)
            _realesrgan_model = RealESRGANer(
                scale=REALESRGAN_SCALE,
                model_path=weights_path,
                model=model_arch,
                device=device,
                half=False,
            )  # type: ignore
            logging.info("Модель RealESRGAN (anime_6B) загружена.")
        except Exception as e:
            logging.error(f"Ошибка загрузки весов RealESRGAN: {e}")
            return pil_img

    # --- апскейл через RealESRGAN ---
    start = time.time()
    try:
        # RealESRGAN ожидает BGR-массив; конвертируем и используем outscale=4
        bgr = cv2.cvtColor(np.array(pil_img.convert('RGB')), cv2.COLOR_RGB2BGR)
        sr_img, _ = _realesrgan_model.enhance(bgr, outscale=REALESRGAN_SCALE)
        sr_img = Image.fromarray(sr_img)
    except Exception as e:
        logging.error(f"RealESRGAN predict error: {e}")
        sr_img = pil_img
    elapsed = time.time() - start
    logging.info(f"RealESRGAN апскейл выполнен за {elapsed:.2f} с")

    # --- дальнейший апскейл x2 + контраст + blur ---
    w, h = sr_img.size
    sr_img = sr_img.resize((w * 2, h * 2), Image.Resampling.LANCZOS)
    sr_img = ImageEnhance.Contrast(sr_img).enhance(REALESRGAN_CONTRAST_ENHANCE_FACTOR)
    sr_img = sr_img.filter(ImageFilter.GaussianBlur(radius=REALESRGAN_GAUSSIAN_BLUR_RADIUS))

    return sr_img

class ScreenCaptureApp:
    def __init__(self, master):
        """Инициализация интерфейса и установка горячих клавиш."""
        self.master = master
        master.title("Screen Capture App")

        # Установка фиксированного размера окна
        master.geometry("265x45")  # Увеличена высота для лучшего отображения

        # Создание фрейма для кнопок
        button_frame = tk.Frame(master)
        button_frame.pack(pady=5, fill=tk.BOTH, expand=True)  # Отступ сверху и растягивание
        
        # Установка минимального размера фрейма
        button_frame.config(width=200, height=40)
        button_frame.pack_propagate(False)  # Запретить изменение размера фрейма

        # Кнопки
        self.capture_button = tk.Button(button_frame, text="Вырезать область экрана", command=self.start_capture, state=tk.NORMAL, bg='gray')
        self.capture_button.grid(row=0, column=0, padx=5, pady=5, sticky="ew")  # Отступ между кнопками

        self.play_button = tk.Button(button_frame, text="Плей", command=self.play_audio, state=tk.NORMAL, bg='gray')
        self.play_button.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        self.pause_button = tk.Button(button_frame, text="Пауза", command=self.pause_audio, state=tk.NORMAL, bg='gray')
        self.pause_button.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        self.start_x = None
        self.start_y = None
        self.rect = None

        # Индикатор загрузки моделей
        self.capture_button.config(text="Загрузка моделей...")
        self.play_button.config(text="Загрузка моделей...")
        self.pause_button.config(text="Загрузка моделей...")
        self.capture_button.config(state=tk.DISABLED)
        self.play_button.config(state=tk.DISABLED)
        self.pause_button.config(state=tk.DISABLED)

        # Флаг готовности моделей
        self.models_ready = False

        # Установка глобальной горячей клавиши Ctrl+Alt+X
        try:
            self.hotkey_id = keyboard.add_hotkey('ctrl+alt+x', self.capture_screen_hotkey, suppress=False)
            logging.info("Горячая клавиша Ctrl+Alt+X зарегистрирована.")
        except Exception as e:
            logging.error(f"Не удалось зарегистрировать горячую клавишу: {e}. Возможно, нужно запустить от имени администратора.")

        logging.info("Программа запущена. Загружаем модели...")

        # Флаг занятости
        self.busy = False

        # Загрузка моделей после инициализации интерфейса
        self.master.after(100, self.load_itt_model)  # Загрузка моделей через 100 мс после инициализации

        self.program_dir = os.path.dirname(os.path.abspath(__file__))  # Папка программы
        # Папка для результатов
        self.work_dir = os.path.join(self.program_dir, "Worked")
        os.makedirs(self.work_dir, exist_ok=True)

        # Папка для временных файлов
        self.tmp_dir = os.path.join(self.program_dir, "tmp")
        os.makedirs(self.tmp_dir, exist_ok=True)

    def load_itt_model(self):
        """Загрузка моделей EasyOCR и TTS, активация кнопок после загрузки."""
        start_time = time.time()
        self.reader = easyocr.Reader(EASYOCR_LANGS, detector=EASYOCR_DETECTOR, recognizer=EASYOCR_RECOGNIZER)  # Загрузка моделей для английского и русского языков
        logging.info(f"Модель EasyOCR загружена за {time.time() - start_time:.2f} секунд.")

        self.capture_button.config(state=tk.NORMAL, bg='green', text="Загрузка моделей...")
        self.play_button.config(text="Загрузка моделей...")
        self.pause_button.config(text="Загрузка моделей...")        

        # Загрузка модели TTS
        self.master.after(100, self.load_tts_model)

    def load_tts_model(self):
        """Загрузка модели TTS Silero."""
        local_file = TTS_MODEL_FILENAME
        if not os.path.isfile(local_file):
            start_time = time.time()
            logging.info("Скачивание модели Silero TTS...")
            torch.hub.download_url_to_file(SILERO_TTS_MODEL_URL, local_file)
            logging.info(f"Модель Silero TTS скачена за {time.time() - start_time:.2f} секунд.")
        start_time = time.time()
        try:
            self.tts_model = torch.package.PackageImporter(local_file).load_pickle("tts_models", "model")
            self.tts_model.to('cpu')
            loading_time = time.time() - start_time
            logging.info(f"Модель Silero TTS загружена за {loading_time:.2f} секунд.")
            self.capture_button.config(state=tk.NORMAL, bg='green', text="Вырезать область экрана")       
            self.play_button.config(state=tk.NORMAL, bg='green', text="Плей")
            self.pause_button.config(text="Загрузка моделей...")            
            # Загрузка модели Super-Resolution (RealESRGAN)
            self.master.after(100, self.load_sr_model)
        except ValueError:
            logging.error("Silero TTS не смог обработать текст (возможно, присутствует латиница). Озвучивание пропущено.")
            self.capture_button.config(state=tk.NORMAL, bg='red', text="Вырезать область экрана")       
            self.play_button.config(state=tk.NORMAL, bg='red', text="Плей")
            self.pause_button.config(state=tk.NORMAL, bg='red', text="Пауза")
            

    def load_sr_model(self):
        """Загрузка модели RealESRGAN для апскейла."""
        try:
            from realesrgan import RealESRGANer
            from basicsr.archs.rrdbnet_arch import RRDBNet  # noqa: WPS433 – из сторонней библиотеки
        except ModuleNotFoundError:
            logging.error("Библиотека realesrgan не найдена; апскейл отключён.")
            self.models_ready = True  # продолжаем работу без SR
            return

        global _realesrgan_model  # noqa: PLW0603 (используем глобал в preprocess_universal)
        if '_realesrgan_model' in globals() and _realesrgan_model is not None:  # type: ignore
            logging.info("RealESRGAN уже загружен ранее.")
            self.models_ready = True
            return

        weights_fname = REALESRGAN_WEIGHTS_FILENAME
        weights_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), weights_fname)

        if not os.path.isfile(weights_path):
            try:
                logging.info("Скачивание весов RealESRGAN…")
                torch.hub.download_url_to_file(
                    REALESRGAN_WEIGHTS_URL,
                    weights_path
                )
                logging.info("Веса RealESRGAN сохранены: %s", weights_path)
            except Exception as e:
                logging.error(f"Не удалось скачать веса RealESRGAN: {e}")
                self.models_ready = True  # продолжаем работу без SR
                return

        start_load = time.time()
        device = torch.device('cpu')
        try:
            # Создаём архитектуру, соответствующую anime-6B (6 блоков)
            model_arch = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=REALESRGAN_NUM_FEAT,
                                 num_block=REALESRGAN_NUM_BLOCK, num_grow_ch=REALESRGAN_NUM_GROW_CH, scale=REALESRGAN_SCALE)
            _realesrgan_model = RealESRGANer(
                scale=REALESRGAN_SCALE,
                model_path=weights_path,
                model=model_arch,
                device=device,
                half=False,
            )  # type: ignore
            load_time = time.time() - start_load
            logging.info(f"Модель RealESRGAN (anime_6B) загружена за {load_time:.2f} секунд.")
            self.capture_button.config(state=tk.NORMAL, bg='green', text="Вырезать область экрана")       
            self.play_button.config(state=tk.NORMAL, bg='green', text="Плей")
            self.pause_button.config(state=tk.NORMAL, bg='green', text="Пауза")
            # Модели загружены
            self.models_ready = True
            logging.info("Программа готова. Нажмите Ctrl + Alt + X для захвата экрана.")
        except Exception as e:
            logging.error(f"Ошибка при инициализации RealESRGAN: {e}")
            _realesrgan_model = None  # type: ignore
        finally:
            # Даже если SR не загрузилась, основная функциональность готова
            self.models_ready = True
        

    def capture_screen_hotkey(self):
        """Обработка горячей клавиши для захвата экрана."""
        if not self.models_ready:
            logging.info("Модели ещё загружаются, подождите…")
            return
        if self.busy:
            logging.info("Занято, новая задача не запускается.")
            return
        self.start_capture()

    def start_capture(self):
        """Скрыть основное окно и сделать скриншот всего экрана."""
        if self.busy:
            return  # двойной щелчок защиты

        self._start_busy()

        self.master.withdraw()
        
        # Таймштамп для текущего цикла
        self.current_ts = datetime.datetime.now().strftime("%Y-%m-%d-%H-%M-%S")

        # Захват всего экрана
        screenshot = pyautogui.screenshot()

        # Временный файл (перезаписывается)
        self.tmp_full_path = os.path.join(self.tmp_dir, "full.png")
        screenshot.save(self.tmp_full_path)

        # Финальная копия в Worked
        self.full_screenshot_path = os.path.join(self.work_dir, f"{self.current_ts}-full-screenshot.png")
        shutil.copy(self.tmp_full_path, self.full_screenshot_path)
        logging.info(f"Скриншот сохранен: {self.full_screenshot_path}")

        # Отобразить скриншот в новом окне
        self.show_screenshot()

    def show_screenshot(self):
        """Показать окно с полноэкранным скриншотом для выделения области."""
        self.screenshot_window = tk.Toplevel(self.master)
        self.screenshot_window.attributes("-fullscreen", True)  # Полноэкранный режим
        self.screenshot_window.attributes("-topmost", True)  # Окно поверх других
        self.screenshot_window.focus_force()  # Сделать окно активным

        # Загрузка изображения полного скриншота из tmp
        img = Image.open(self.tmp_full_path)
        self.img_tk = ImageTk.PhotoImage(img)

        # Отображение изображения на канвасе
        self.canvas = tk.Canvas(self.screenshot_window, width=img.width, height=img.height)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.img_tk)

        # Привязка событий мыши
        self.canvas.bind("<ButtonPress-1>", self.on_button_press)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_button_release)

        logging.info("Скриншот отображен. Выделите область.")

    def on_button_press(self, event):
        """Начало выделения области мышью."""
        self.start_x = event.x
        self.start_y = event.y
        self.rect = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y, outline="red")
        logging.info(f"Начало выделения области: ({self.start_x}, {self.start_y})")

    def on_mouse_drag(self, event):
        """Обновление прямоугольника выделения при движении мыши."""
        if self.rect is None or self.start_x is None or self.start_y is None:
            return
        self.canvas.coords(self.rect, self.start_x, self.start_y, event.x, event.y)

    def on_button_release(self, event):
        """Завершение выделения области и запуск обработки."""
        end_x, end_y = event.x, event.y
        if self.start_x is None or self.start_y is None:
            logging.warning("Начальные координаты выделения не установлены, действие отменено.")
            self._end_busy()
            return
        logging.info(f"Завершение выделения области: ({end_x}, {end_y})")
        
        # Обработка выделенной области
        self.process_selection(self.start_x, self.start_y, end_x, end_y)
        
        # Закрыть окно со скриншотом после обработки
        #self.screenshot_window.destroy()  # Закрываем окно со скриншотом
        
        # Показать основное окно снова
        self.master.deiconify()
        self.master.lower()  # Окно появится, но не будет поверх других и не получит фокус

    def process_selection(self, x1, y1, x2, y2):
        """Обработка выделенной области: сохранение, распознавание, озвучивание."""
        if abs(x2 - x1) < 3 or abs(y2 - y1) < 3:
            logging.warning("Слишком маленькая область выделения, действие отменено.")
            messagebox.showwarning("Внимание", "Слишком маленькая область выделения!")
            self._end_busy()
            return
        # Отметка времени начала задания
        self.task_start_time = time.time()

        # Захват выделенной области
        screenshot = pyautogui.screenshot(region=(x1, y1, x2 - x1, y2 - y1))

        # ПРЕПРОЦЕССИНГ
        screenshot = preprocess_universal(screenshot)

        # Временный файл (перезаписывается)
        self.tmp_crop_path = os.path.join(self.tmp_dir, "crop.png")
        screenshot.save(self.tmp_crop_path)

        # Финальная копия в Worked
        self.selection_path = os.path.join(self.work_dir, f"{self.current_ts}-crop.png")
        shutil.copy(self.tmp_crop_path, self.selection_path)
        logging.info(f"Выделенная область сохранена: {self.selection_path}")

        # Закрыть окно со скриншотом после захвата
        self.screenshot_window.destroy()  # Закрываем окно со скриншотом

        # Распознавание текста
        ocr_start = time.time()
        result = self.reader.readtext(self.tmp_crop_path)
        ocr_time = time.time() - ocr_start
        recognized_text = " ".join([text[1] for text in result])
        logging.info(f"Распознанный текст: {recognized_text}")
        logging.info(f"OCR завершён за {ocr_time:.2f} секунд")

        # Сохраняем исходный распознанный текст
        recognized_txt_path = os.path.join(self.work_dir, f"{self.current_ts}-recognized.txt")
        with open(recognized_txt_path, 'w', encoding='utf-8') as f:
            f.write(recognized_text)
        logging.info(f"Распознанный текст сохранён: {recognized_txt_path}")

        if not recognized_text.strip():
            logging.warning("Текст не распознан.")
            messagebox.showinfo("Результат", "Текст не распознан!")
            self._end_busy()
            return

        # Коррекция слов по словарю до дальнейшей обработки
        corrected_text = correct_text_via_dict(recognized_text)
        dict_txt_path = os.path.join(self.work_dir, f"{self.current_ts}-dict.txt")
        with open(dict_txt_path, 'w', encoding='utf-8') as f:
            f.write(corrected_text)
        logging.info(f"Текст после словарной коррекции: {corrected_text}")
        logging.info(f"Словарь-файл сохранён: {dict_txt_path}")

        # Обработка текста
        proc_start = time.time()
        processed_text = self.process_text(corrected_text)
        proc_time = time.time() - proc_start
        logging.info(f"Обработанный текст: {processed_text}")
        logging.info(f"Обработка текста завершена за {proc_time:.2f} секунд")

        # Сохраняем обработанный текст
        processed_txt_path = os.path.join(self.work_dir, f"{self.current_ts}-processed.txt")
        with open(processed_txt_path, 'w', encoding='utf-8') as f:
            f.write(processed_text)
        logging.info(f"Обработанный текст сохранён: {processed_txt_path}")

        # Преобразование текста в речь
        self.text_to_speech_silero(processed_text)

        # Завершено, возвращаем интерфейс
        self._end_busy()

    def process_text(self, text):
        """Преобразование диапазонов, цифр (в том числе отрицательных) в слова, замена сокращённых единиц, замена точки на многоточие, добавление плюса перед ударной гласной."""
        # 1. Замена диапазонов вида 'число-число' на 'от <число1> до <число2>'
        def range_replacer(match):
            n1, n2 = match.group(1), match.group(2)
            try:
                n1w = num2words(int(n1), lang='ru')
                n2w = num2words(int(n2), lang='ru')
                return f"от {n1w} до {n2w}"
            except Exception:
                return match.group(0)

        text = re.sub(r'(\d+)-(\d+)', range_replacer, text)

        # 1b. Дробные числа вида 1.53 или 2,7 → "один и пятьдесят три"
        def decimal_replacer(match):
            int_part, frac_part = match.group(1), match.group(2)
            try:
                int_words = num2words(int(int_part), lang='ru')
                frac_words = num2words(int(frac_part.lstrip('0') or '0'), lang='ru')
                return f"{int_words} и {frac_words}"
            except Exception:
                return match.group(0)

        text = re.sub(r'(?<!\d)(-?\d+)[\.,](\d+)', decimal_replacer, text)

        # 2. Преобразование отдельных чисел (в том числе отрицательных) в текст
        def num_replacer(match):
            token = match.group(0)
            if token.lstrip('-').isdigit():
                try:
                    return num2words(int(token), lang='ru')
                except Exception:
                    return token
            return token

        text = re.sub(r'(?<!\d)-(\d+)|\b\d+\b', lambda m: num_replacer(m), text)

        # 3. Замена сокращённых единиц измерения на полные слова
        units = {
            'см': 'сантиметр',
            'мм': 'миллиметр',
            'м': 'метр',
            'кг': 'килограмм',
            'г': 'грамм',
            'л': 'литр',
            'ч': 'час',
            'мин': 'минута',
            'сек': 'секунда',
        }
        for short, full in units.items():
            text = re.sub(rf'\b{short}(?=[\.,:;\s]|$)', full, text)

        # 4. Замена точки на многоточие в конце строки
        text = text.rstrip()
        if text.endswith('. '):
            text = text[:-1] + '... '

        # 5. Добавление плюса перед ударной гласной
        text = add_stress_plus(text)

        # 6. Вставка пауз между предложениями и абзацами
        text = prepare_text_for_tts(text)

        return text

    def text_to_speech(self, text):
        """Преобразование текста в речь и воспроизведение."""
        self.text_to_speech_silero(text)

    def text_to_speech_silero(self, text):
        """TTS через Silero."""
        start_time = time.time()
        try:
            audio = self.tts_model.apply_tts(text=text, speaker=TTS_SPEAKER, sample_rate=TTS_SAMPLE_RATE)  # aidar, baya, kseniya, xenia, eugene, random
        except ValueError:
            logging.error("Silero TTS не смог обработать текст (возможно, присутствует латиница). Озвучивание пропущено.")
            return
        logging.info(f"TTS преобразовал текст в аудио за {time.time() - start_time:.2f} секунд.")
        # Итоговый аудиофайл в папке Worked
        audio_filename = f"{getattr(self, 'current_ts', datetime.datetime.now().strftime('%Y-%m-%d-%H-%M-%S'))}-audio.wav"
        self.audio_file = os.path.join(self.work_dir, audio_filename)
        sf.write(self.audio_file, audio.numpy(), TTS_SAMPLE_RATE)
        logging.info(f"Аудио сохранено во временный файл: {self.audio_file}")
        self.play_audio()

    def play_audio(self):
        """Воспроизведение аудиофайла."""
        if hasattr(self, 'audio_file') and os.path.isfile(self.audio_file):
            data, samplerate = sf.read(self.audio_file)
            # Лог общего времени выполнения задания
            if hasattr(self, 'task_start_time'):
                total_time = time.time() - self.task_start_time
                logging.info(f"Общее время выполнения задания {total_time:.2f} секунд")
            sd.play(data, samplerate)
            sd.wait()
            logging.info("Воспроизведение аудио.")
        else:
            logging.error("Аудиофайл не найден для воспроизведения.")

    def pause_audio(self):
        """Пауза аудио (функция не реализована)."""
        logging.info("Пауза аудио (функция не реализована).")

    def _set_buttons_state(self, state):
        """Установить состояние основных кнопок интерфейса."""
        for btn in (self.capture_button, self.play_button, self.pause_button):
            btn.config(state=state)

    def _start_busy(self):
        """Перейти в состояние 'занято'."""
        self.busy = True
        self._set_buttons_state(tk.DISABLED)

    def _end_busy(self):
        """Завершить состояние 'занято'."""
        self.busy = False
        self._set_buttons_state(tk.NORMAL)

if __name__ == "__main__":
    root = tk.Tk()
    app = ScreenCaptureApp(root)
    root.mainloop()

