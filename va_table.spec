# -*- mode: python ; coding: utf-8 -*-
# 実行ファイル（dist\VA_Table.exe）を作る（標準 02「ビルドと配布物」。1つのファイルの exe、画面のみ）。
# 作り方：python -m PyInstaller va_table.spec --noconfirm

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs
#
# 入れるもの：ウィンドウのアイコン（assets の .ico。Tk のウィンドウには実行時にファイルとして読ませるため、展開先の assets に入れる）
# 入れないもの：試験の部品、ほかの GUI、PyMuPDF（AGPL）など MIT License と両立しない部品

datas = [
    ('assets/VA_Table.ico', 'assets'),
    # ボタンのアイコン（VA Document から写した PNG と、Fluent UI System Icons の LICENSE）。SVG（もと）は入れない
    ('src/va_table/icons/png', 'va_table/icons/png'),
    ('src/va_table/icons/LICENSE', 'va_table/icons'),
]
# エクスプローラーからのドラッグアンドドロップ（tkinterdnd2 の tkdnd。Tcl のファイルと DLL。VA Document の va_document.spec と同じ）
datas += collect_data_files('tkinterdnd2')
# 同梱の IPA書体（assets/fonts。Mac などで使う）は入れない（Windows ではＭＳ 明朝を使う。fonts.default_fonts）
excludes = ['pytest', 'fitz', 'pymupdf', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'matplotlib', 'numpy', 'pandas']

a = Analysis(
    ['main.py'],
    pathex=['src'],
    binaries=collect_dynamic_libs('tkinterdnd2'),
    datas=datas,
    hiddenimports=['tkinterdnd2'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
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
    name='VA_Table',
    icon='assets/VA_Table.ico',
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
)
