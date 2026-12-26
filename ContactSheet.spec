# Builds dist/ContactSheet.exe:  pyinstaller ContactSheet.spec
#
# Everything goes into one file: Python, Qt, the sign-in browser, the download
# engine and ffmpeg.

import fnmatch
import importlib
import sys

from PyInstaller.utils.hooks import collect_submodules, copy_metadata
from PyInstaller.utils.win32 import versioninfo as vi

sys.path.insert(0, SPECPATH)
from contactsheet import APP_NAME, VERSION


def standard_library():
    """Modules a future engine release might want, though this one doesn't."""
    skip = {"antigravity", "this", "idlelib", "tkinter", "turtle",
            "turtledemo", "lib2to3", "test", "ensurepip", "venv"}
    names = []
    for name in sorted(sys.stdlib_module_names - skip):
        if name.startswith("_"):
            continue
        try:
            importlib.import_module(name)
        except ImportError:
            continue    # belongs to another operating system
        names.append(name)
    return names


a = Analysis(
    ["app.py"],
    pathex=[SPECPATH],
    datas=[("contactsheet/assets", "contactsheet/assets"),
           *copy_metadata("gallery-dl"), *copy_metadata("yt-dlp")],
    hiddenimports=[
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        # The engine looks these up by name, which PyInstaller can't see.
        *collect_submodules("gallery_dl"), *collect_submodules("yt_dlp"),
        *collect_submodules("concurrent"),
        *collect_submodules("email"), *collect_submodules("xml"),
        *collect_submodules("http"), *standard_library()],
    excludes=["tkinter", "numpy", "PIL", "IPython", "matplotlib"],
)

# PyInstaller brings along every part of Qt that could be involved. These are
# the ones the window and the sign-in browser really load.
QT_LIBRARIES = {
    "Core", "Gui", "Network", "OpenGL", "Positioning", "PrintSupport", "Qml",
    "QmlMeta", "QmlModels", "QmlWorkerScript", "Quick", "QuickWidgets", "Svg",
    "WebChannel", "WebEngineCore", "WebEngineWidgets", "Widgets",
}
QT_PLUGINS = {
    "platforms/qwindows.dll", "styles/*", "imageformats/*", "iconengines/*",
    "tls/*", "networkinformation/*",
}
LOCALES = {"en-US.pak", "en-GB.pak", "bn.pak", "hi.pak"}

# Not used at all, or already part of Windows 10 and 11.
UNUSED = {
    "PySide6/qml/*", "PySide6/translations/*.qm",
    "PySide6/resources/qtwebengine_devtools_resources*",
    "api-ms-win-*.dll", "ucrtbase.dll", "icu*.dll",
}


def needed(entry):
    name = entry[0].replace("\\", "/")
    folder, _, file = name.rpartition("/")
    if folder == "PySide6" and file.startswith("Qt6") and \
            file.endswith(".dll"):
        return file[3:-4] in QT_LIBRARIES
    if folder.startswith("PySide6/plugins/"):
        plugin = name.removeprefix("PySide6/plugins/")
        return any(fnmatch.fnmatch(plugin, wanted) for wanted in QT_PLUGINS)
    if folder.endswith("qtwebengine_locales"):
        return file in LOCALES
    return not any(fnmatch.fnmatch(name, pattern) for pattern in UNUSED)


a.binaries = [entry for entry in a.binaries if needed(entry)]
a.datas = [entry for entry in a.datas if needed(entry)]

number = tuple(int(part) for part in VERSION.split(".")) + (0,)
details = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=number, prodvers=number),
    kids=[
        vi.StringFileInfo([vi.StringTable("040904B0", [
            vi.StringStruct("ProductName", APP_NAME),
            vi.StringStruct("FileDescription",
                            f"{APP_NAME}, an Instagram downloader"),
            vi.StringStruct("ProductVersion", VERSION),
            vi.StringStruct("FileVersion", VERSION),
            vi.StringStruct("OriginalFilename", "ContactSheet.exe"),
        ])]),
        vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])]),
    ])

exe = EXE(
    PYZ(a.pure), a.scripts, a.binaries, a.datas,
    name="ContactSheet",
    icon="contactsheet/assets/icon.ico",
    version=details,
    console=False,
    upx=False,          # packed files set off virus scanners
)
