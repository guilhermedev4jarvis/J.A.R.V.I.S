# -*- mode: python ; coding: utf-8 -*-
# Build:  py -3 -m pip install pyinstaller
#         py -3 -m PyInstaller --noconfirm jarvis.spec
# Output: dist/JarvisOS/JarvisOS.exe

block_cipher = None

a = Analysis(
    ['main/__main__.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('config', 'config'),
        ('dashboard/static', 'dashboard/static'),
        ('Modelfile', '.'),
        ('INICIAR_OFFLINE.bat', '.'),
    ],
    hiddenimports=[
        'PyQt6', 'PyQt6.QtCore', 'PyQt6.QtGui', 'PyQt6.QtWidgets',
        'core.paths', 'core.fast_path', 'core.llm_client',
        'main.preboot_loading_screen', 'main.boot_selector',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JarvisOS',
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
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='JarvisOS',
)
