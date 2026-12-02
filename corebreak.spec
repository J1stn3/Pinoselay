# -*- mode: python ; coding: utf-8 -*-
"""One file. The player only needs Pinoselay.exe."""

from PyInstaller.utils.hooks import collect_all

pygame_datas, pygame_binaries, pygame_hidden = collect_all("pygame")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=pygame_binaries,
    datas=[("assets", "assets"), ("config", "config"), ("LICENSE", ".")] + pygame_datas,
    hiddenimports=pygame_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Pinoselay",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
