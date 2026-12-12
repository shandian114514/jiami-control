# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
datas = [('payload', 'payload'), ('assets', 'assets')]
datas += collect_data_files('qfluentwidgets')
hiddenimports = ['win32com.client', 'pythoncom', 'pywintypes']
hiddenimports += collect_submodules('qframelesswindow')
a = Analysis(['installer.py'], pathex=[], binaries=[], datas=datas,
             hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
             runtime_hooks=[], excludes=['torch','torchvision','transformers',
             'onnxruntime','scipy','pandas','matplotlib','cv2','soundfile',
             'lxml','openpyxl','sklearn','numba','llvmlite','tensorflow',
             'jax','IPython','notebook','pytest',
             'PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets',
             'PySide6.QtWebEngineQuick','PySide6.QtWebChannel',
             'PySide6.QtTest','PySide6.QtQuickTest'], noarchive=False, optimize=0)
_drop = ('webengine','qt6test','qttest','devtools_resources')
a.datas = [x for x in a.datas if not any(k in x[0].replace('\\','/').lower() for k in _drop)]
a.binaries = [x for x in a.binaries if not any(k in x[0].replace('\\','/').lower() for k in _drop)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='JiaMiControl-Setup',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False, icon=['assets/app.ico'],
          version='version_info.txt')
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='JiaMiControl-Setup')
