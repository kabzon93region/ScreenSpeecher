# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the self-contained ScreenSpeecher release.

Build from the repository root with build_exe.ps1.  Model files are staged in
build_bundle by that script, so they are never committed to Git.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = Path(os.environ.get("SCREENSPEECHER_ROOT", os.getcwd())).resolve()
BUNDLE = Path(
    os.environ.get("SCREENSPEECHER_BUNDLE", str(ROOT / "build_bundle"))
).resolve()
CONSOLE = os.environ.get("SCREENSPEECHER_BUILD_CONSOLE") == "1"

datas = [
    (str(ROOT / "model.pt"), "."),
    (str(ROOT / "RealESRGAN_x4plus_anime_6B.pth"), "."),
    (str(ROOT / "russian-dict.txt"), "."),
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "THIRD_PARTY_LICENSES"), "THIRD_PARTY_LICENSES"),
    (str(ROOT / "LICENSE.md"), "."),
    (str(ROOT / "NOTICE.md"), "."),
    (str(ROOT / "README.md"), "."),
    (str(BUNDLE / "models" / "easyocr"), os.path.join("models", "easyocr")),
    (str(BUNDLE / "ruaccent"), "ruaccent"),
]
binaries = []
hiddenimports = [
    "PIL.ImageGrab",
    "PIL.ImageTk",
    "keyboard",
    "tkinter",
    "tkinter.ttk",
    "tkinter.messagebox",
    "tkinter.filedialog",
    "dawg_python",
    "torch.package",
]

for package in (
    "easyocr",
    "ruaccent",
    "num2words",
    "pystray",
    "razdel",
    "pymorphy3",
    "pymorphy3_dicts_ru",
    "dawg_python",
):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

# torchvision 0.29 loads its native extensions by explicit path (the bundled
# hook still looks for the old torchvision._C / torchvision.image names).
torchvision_spec = importlib.util.find_spec("torchvision")
if torchvision_spec is not None and torchvision_spec.origin:
    torchvision_dir = Path(torchvision_spec.origin).resolve().parent
    for pattern in ("*.pyd", "*.dll"):
        for native_file in sorted(torchvision_dir.glob(pattern)):
            binaries.append((str(native_file), "torchvision"))

for distribution in (
    "torch",
    "torchvision",
    "easyocr",
    "onnxruntime",
    "ruaccent",
    "pymorphy3",
    "pymorphy3-dicts-ru",
    "DAWG2-Python",
    "num2words",
    "pystray",
    "soundfile",
    "sounddevice",
    "razdel",
    "python-bidi",
    "Pillow",
    "numpy",
    "scipy",
    "scikit-image",
    "opencv-python-headless",
    "keyboard",
    "loguru",
    "tifffile",
    "imageio",
):
    try:
        datas += copy_metadata(distribution)
    except Exception:
        pass

analysis = Analysis(
    [str(ROOT / "ScreenSpeecher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "iniconfig",
        "pluggy",
        "pygments",
        "shapely",
        "pyclipper",
        "easyocr.detection_db",
        "easyocr.DBNet",
        "easyocr.trainer",
    ],
    noarchive=False,
)


def _keep_binary(entry):
    base = os.path.basename(str(entry[0])).lower()
    if base.startswith("opencv_videoio_ffmpeg") and base.endswith(".dll"):
        return False
    if (
        base.endswith(".dll")
        and (base.startswith("libgeos") or base.startswith("geos-") or base.startswith("geos_c-"))
    ):
        return False
    if base.startswith("pyclipper") and (base.endswith(".pyd") or base.endswith(".dll")):
        return False
    if base.startswith("libportaudio") and base != "libportaudio64bit.dll":
        return False
    return True


analysis.binaries = [entry for entry in analysis.binaries if _keep_binary(entry)]


def _keep_data(entry):
    name = str(entry[0]).replace("\\", "/").lower()
    base = os.path.basename(name)
    if "_sounddevice_data/portaudio-binaries/" in name:
        return base == "libportaudio64bit.dll" or base == "readme.md"
    return True


analysis.datas = [entry for entry in analysis.datas if _keep_data(entry)]

pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="ScreenSpeecher",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=CONSOLE,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "ScreenSpeecher.ico"),
    version=str(ROOT / "version_info.txt"),
)
