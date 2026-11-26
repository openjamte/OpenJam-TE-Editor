# PyInstaller spec: one self-contained NBAJamEditor.exe (Python, Tk, Pillow, the editor).
# Build with build_exe.bat. No game data goes in: only the code and data/attrib_names.txt.
import glob

ant_scripts = [(p, "ant/scripts") for p in glob.glob("ant/scripts/*.py")]

a = Analysis(
    ["nbajam_editor.py"],
    pathex=[".", "editor", "ant/scripts"],
    datas=[("data/attrib_names.txt", "data")] + ant_scripts,
    # used by the index scripts, which run from source files at first launch
    hiddenimports=["build_indexes", "player_editor", "jampatch", "patch_window", "texture_browser", "live", "live_panel", "numpy", "antfile", "antdat", "antref", "common", "kinds",
                   "sqlite3", "json", "uuid", "shutil", "collections", "PIL.DdsImagePlugin", "PIL.ImageTk"],
    excludes=["matplotlib", "PyQt5", "PySide6", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="NBAJamEditor",
    console=False,
    upx=False,
)
