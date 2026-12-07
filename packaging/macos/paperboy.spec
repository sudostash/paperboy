# PyInstaller spec for Paperboy.app (macOS). Run it with packaging/macos/build.sh, which
# makes the icon first and checks the app it builds.
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

import paperboy

HERE = Path(SPECPATH)
ICON = os.environ.get("PAPERBOY_ICON", str(HERE.parents[1] / "build" / "Paperboy.icns"))

# The tools import some modules only when run, and start the helper processes by name.
hidden = collect_submodules("paperboy")
datas = collect_data_files("paperboy")        # the app's page, the fonts

a = Analysis(
    [str(HERE / "Paperboy.py")],
    hiddenimports=hidden,
    datas=datas,
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Paperboy",
    console=False,          # a window app: no Terminal
    argv_emulation=False,
    codesign_identity=None,  # unsigned (PyInstaller still signs it ad hoc, as Apple
                             # silicon requires)
)
coll = COLLECT(exe, a.binaries, a.datas, name="Paperboy")

FOLDER = ("Paperboy opens and saves the files you choose there.")
app = BUNDLE(
    coll,
    name="Paperboy.app",
    icon=ICON,
    bundle_identifier="com.sudostash.paperboy",
    version=paperboy.__version__,
    info_plist={
        "CFBundleDisplayName": paperboy.DISPLAY_NAME,
        "CFBundleName": paperboy.DISPLAY_NAME,
        "CFBundleShortVersionString": paperboy.__version__,
        "CFBundleVersion": paperboy.__version__,
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSHumanReadableCopyright": "MIT License",
        # What macOS shows when the app first opens a file in one of these places.
        "NSDocumentsFolderUsageDescription": FOLDER,
        "NSDesktopFolderUsageDescription": FOLDER,
        "NSDownloadsFolderUsageDescription": FOLDER,
        "NSRemovableVolumesUsageDescription": FOLDER,
        "NSNetworkVolumesUsageDescription": FOLDER,
    },
)
