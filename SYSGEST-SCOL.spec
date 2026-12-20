# -*- mode: python ; coding: utf-8 -*-
# Configuration PyInstaller de SYSGEST-SCOL — à lancer via build_exe.bat.
#   Mode dossier (recommandé) : pyinstaller --noconfirm SYSGEST-SCOL.spec
#   Mode fichier unique       : set SYSGEST_ONEFILE=1 && pyinstaller --noconfirm SYSGEST-SCOL.spec
#
# ⚠ Ne pas régénérer ce fichier avec « pyinstaller app/main.py » : le point d'entrée doit être
#   run_sysgest.py, et les écrans (chargés dynamiquement) ainsi que app/resources doivent être inclus.
import os

from PyInstaller.utils.hooks import collect_submodules

ONEFILE = os.environ.get("SYSGEST_ONEFILE") == "1"
NAME = "SYSGEST-SCOL"

# Les écrans sont chargés dynamiquement (importlib) : on déclare tout le paquet app.
hidden = collect_submodules("app") + [
    "PySide6.QtSvg",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtPrintSupport",
    "openpyxl",
    "reportlab.graphics.barcode.common",
]

excludes = [
    "tkinter", "matplotlib", "IPython", "pytest", "PyInstaller",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtBluetooth", "PySide6.QtLocation",
]

a = Analysis(
    ["run_sysgest.py"],
    pathex=["."],
    binaries=[],
    datas=[("app/resources", "app/resources")],
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name=NAME, console=False, icon="app/resources/icons/app.ico",
        upx=False, runtime_tmpdir=None,
    )
else:
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True, name=NAME, console=False, icon="app/resources/icons/app.ico", upx=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)
