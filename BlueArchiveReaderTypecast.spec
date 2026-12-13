# Separate Typecast edition: no credentials, screenshots, settings or tests.
from PyInstaller.utils.hooks import collect_all

sdk_data, sdk_binaries, sdk_hidden = collect_all("winsdk")
a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=sdk_binaries,
    datas=sdk_data,
    hiddenimports=sdk_hidden + ["win32timezone", "win32com.shell.shell", "win32com.shell.shellcon"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "unittest", "tests", "typecast", "pydantic", "aiohttp"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="BlueArchiveReaderTypecast",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    uac_admin=False,
    uac_uiaccess=False,
)
