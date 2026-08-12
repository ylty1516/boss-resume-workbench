# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / 'packaging' / 'defaults' / 'job_config.json'), '.'),
    (str(ROOT / 'packaging' / 'defaults' / 'api_config.json'), '.'),
    (str(ROOT / 'selectors.json'), '.'),
]
webui_files = (
    'index.html',
    'styles.css',
    'app.js',
    'wave.js',
    'three.core.min.js',
    'three.module.min.js',
)
datas += [(str(ROOT / 'webui' / name), 'webui') for name in webui_files]
datas += [
    (str(path), 'webui/assets')
    for path in sorted((ROOT / 'webui' / 'assets').iterdir())
    if path.is_file()
]
datas += collect_data_files('DrissionPage')

hiddenimports = collect_submodules('DrissionPage')
hiddenimports += collect_submodules('keyring')
hiddenimports += collect_submodules('win32ctypes')

analysis = Analysis(
    [str(ROOT / 'bossmaster.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'pytest'],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name='BossResumeFilter',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

collect = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='BossResumeFilter',
)
