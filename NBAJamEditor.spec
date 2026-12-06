# PyInstaller spec: one self-contained OpenJamTE-Editor.exe (Python, Tk, Pillow, the editor).
# Build with build_exe.bat. No game data goes in: only the code and data/attrib_names.txt, the classic announcer map
# and the arcade rosters (names and addresses, nothing of the arcade game).
import glob
import os

ant_scripts = [(p, "ant/scripts") for p in glob.glob("ant/scripts/*.py")]

a = Analysis(
    ["nbajam_editor.py"],
    pathex=[".", "editor", "editor/arcade", "ant/scripts"],
    # the game's music encoder (github driftyz700/ealayer3-nfsw, BSD; built locally, see
    # docs/RUNTIME_FINDINGS.md, Music) for the Music tab's title song, when it has been built
    binaries=[(p, ".") for p in glob.glob("editor/ealayer3.exe")],
    # classic.py: the announcer map, and the arcade rosters rip_sprites names heads by (it looks
    # beside itself, which in the exe is the bundle's top)
    datas=[("data/attrib_names.txt", "data"), ("data/classic_announcer.tsv", "data")]
          + [(p, "data") for p in glob.glob("editor/arcade/data/*.tsv")] + ant_scripts
          # the Animations tab's 3D view: three.js (MIT)
          + [(p, os.path.dirname(p)) for p in glob.glob("ant/viewer/three/**/*", recursive=True) if os.path.isfile(p)],
    # used by the index scripts, which run from source files at first launch
    hiddenimports=["build_indexes", "player_editor", "jampatch", "patch_window", "texture_browser", "live", "live_panel", "numpy", "antfile", "antdat", "antref", "common", "kinds",
                   "sqlite3", "json", "uuid", "shutil", "collections", "PIL.DdsImagePlugin", "PIL.ImageTk",
                   "classic", "intro_song", "music_replace", "rip_sprites", "rip_sounds", "romset", "announcer", "teampack",
                   "anim_tab", "anim_to_bvh", "bvh_to_anim", "bvh_gif", "player_gltf", "player_model", "player_viewer_html", "webbrowser"],
    excludes=["matplotlib", "PyQt5", "PySide6", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="OpenJamTE-Editor",
    console=False,
    upx=False,
)
