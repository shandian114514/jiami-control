# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_submodules

datas = [('assets', 'assets')]
hiddenimports = ['keyboard._winkeyboard']
datas += collect_data_files('qfluentwidgets')
hiddenimports += collect_submodules('qframelesswindow')


a = Analysis(
    ['app_grid.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'torch','torchvision','torchaudio','transformers','onnxruntime',
        'scipy','pandas','matplotlib','cv2','soundfile','lxml','openpyxl',
        'sklearn','numba','llvmlite','tensorflow','jax','IPython','notebook',
        'pytest','setuptools','pip','wheel','tkinter',
        'PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineQuick','PySide6.QtWebChannel',
        'PySide6.QtTest','PySide6.QtQuickTest',
    ],
    noarchive=False,
    optimize=0,
)
_drop = ('webengine','qt6test','qttest','devtools_resources')
a.datas = [x for x in a.datas if not any(k in x[0].replace('\\','/').lower() for k in _drop)]
a.binaries = [x for x in a.binaries if not any(k in x[0].replace('\\','/').lower() for k in _drop)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='嘉米智控',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/app.ico'],
    version='version_info.txt',
)


coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='嘉米智控',
)
