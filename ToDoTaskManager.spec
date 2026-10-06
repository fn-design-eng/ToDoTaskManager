# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import os
import sys

root = Path(SPECPATH)
# 開発環境の補助ツールが持つ同名DLLを取り込まないよう、探索先を限定します。
windows = Path(os.environ.get('SystemRoot', r'C:\Windows'))
os.environ['PATH'] = os.pathsep.join([str(Path(sys.base_prefix)), str(Path(sys.base_prefix) / 'Scripts'), str(windows / 'System32'), str(windows)])
a = Analysis(
    [str(root / 'app.py')],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / 'web'), 'web'), (str(root / 'assets' / 'icon.svg'), 'assets')],
    hiddenimports=['PySide6.QtWebEngineWidgets', 'PySide6.QtWebChannel'],
    hookspath=[str(root / 'hooks')],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PySide6.QtMultimedia', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets'],
    noarchive=False,
)
# QtGui/QtQmlが列挙する任意プラグインはHTMLの画面で使いません。
# GPLのみのVirtualKeyboard/Quick3D部品、デバッグ用プラグインも除外します。
def needed_binary(entry):
    path = entry[0].replace('\\', '/').lower()
    name = Path(path).name
    if name in {'qpdf.dll', 'qt6pdf.dll', 'qt6pdfwidgets.dll', 'qtvirtualkeyboardplugin.dll'}:
        return False
    if '/qmltooling/' in path:
        return False
    if name.startswith(('qt6quick3d', 'qt6virtualkeyboard')):
        return False
    if name.startswith('icu') and name.endswith('.dll'):
        return False
    return True

a.binaries = [entry for entry in a.binaries if needed_binary(entry)]
a.datas = [entry for entry in a.datas if '.debug.' not in entry[0].lower()]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name='ToDoTaskManager', debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=False,
    version=str(root / 'scripts' / 'version_info.txt'),
    icon=str(root / 'assets' / 'icon.ico'),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ToDoTaskManager')
