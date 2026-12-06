# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = [('sunmun.ico', '.')]
hiddenimports = ['pystray._win32']
datas += collect_data_files('tzdata')

# 只保留 Windows 托盘后端；其它平台的 pystray 后端会拉进 Pillow/setuptools，
# 运行时用不到，还会让程序启动时多加载 ssl。
excludes = [
    'PIL',
    'setuptools',
    'pkg_resources',
    'pystray._xorg',
    'pystray._darwin',
    'pystray._gtk',
    'pystray._appindicator',
    'pystray._util.gtk',
    'pystray._util.notify_dbus',
]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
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
    name='主题自动切换',
    icon='sunmun.ico',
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
