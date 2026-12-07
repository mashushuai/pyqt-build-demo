# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['main_ui.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('ui', 'ui'),
        ('worker', 'worker'),
        ('1.c\'s\'v', '.'),
    ],
    hiddenimports=[
        "serial.tools.list_ports",
        "PySide6.QtGui",
        "PySide6.QtCore",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='流程工具',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='流程工具',
)
