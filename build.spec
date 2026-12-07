# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：把 cdg 打成单文件 EXE。

    python -m PyInstaller build.spec --clean --noconfirm

产物：dist/cdg.exe（单文件，不需要 Python 环境）
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH)

block_cipher = None

# 只打包真正需要的模块，避免把整个标准库塞进去
hiddenimports = [
    "claude_desktop_gateway.cli",
    "claude_desktop_gateway.gui",
    "claude_desktop_gateway.configlib",
    "claude_desktop_gateway.models",
    "claude_desktop_gateway.paths",
    "claude_desktop_gateway.urlrules",
    "claude_desktop_gateway.ui",
    "claude_desktop_gateway.forwarder",
    "claude_desktop_gateway.tlsproxy",
    "claude_desktop_gateway.cloudgw",
    "claude_desktop_gateway.cloudserver",
    "claude_desktop_gateway.mkcert",
    "claude_desktop_gateway.svcmgr",
    "claude_desktop_gateway.theme",
    "claude_desktop_gateway.maptable",
    "claude_desktop_gateway.catalog",
    "claude_desktop_gateway.wizard",
    "claude_desktop_gateway.config",
]

excludes = [
    "matplotlib", "numpy", "pandas", "scipy",
    "PyQt5", "PyQt6", "PySide2", "PySide6",
    "IPython", "jupyter", "notebook", "pytest",
    "setuptools", "pip", "wheel",
]

a = Analysis(
    [str(ROOT / "entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="cdg",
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
    icon=None,
)
