"""Where things are.

game_root is the OpenJam game folder (the one with nbajam_ofe.exe and data\\). It comes from,
in order: the NBAJAM_GAME environment variable, config.json, or a search of the usual places.
The editor asks with a folder picker when none of those finds it, and remembers the answer.

Run from source, config.json and the generated indexes (ant\\out) live in this folder.
Run as the packaged exe, they live in %APPDATA%\\NBAJamOFETools.
"""
import glob
import json
import os
import sys

FROZEN = getattr(sys, "frozen", False)
ROOT = os.path.dirname(os.path.abspath(__file__))
CODE_ROOT = getattr(sys, "_MEIPASS", ROOT)  # bundled read-only files
if FROZEN:
    USER_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "NBAJamOFETools")
else:
    USER_DIR = ROOT
os.makedirs(USER_DIR, exist_ok=True)

CONFIG = os.path.join(USER_DIR, "config.json")
ATTRIB_NAMES = os.path.join(CODE_ROOT, "data", "attrib_names.txt")
ANT_SCRIPTS = os.path.join(CODE_ROOT, "ant", "scripts")
ANT_OUT = os.path.join(USER_DIR, "ant", "out")
ATTRIB_REL = os.path.join("data", "xenon", "bigs", "attribdb_big.ast")


def _load_cfg():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def is_game(path):
    return bool(path) and os.path.exists(os.path.join(path, ATTRIB_REL))


def find_game():
    """Look for an unpacked OpenJam game in the usual places; '' if none."""
    here = os.path.dirname(sys.executable if FROZEN else ROOT)
    roots = [here, os.path.dirname(here)]
    home = os.path.expanduser("~")
    for base in (home, os.path.join(home, "Games"), os.path.join(home, "Downloads"),
                 os.path.join(home, "Desktop"), os.path.join(home, "Documents"), "C:\\Games", "D:\\Games",
                 os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
        if base and os.path.isdir(base):
            roots += glob.glob(os.path.join(base, "*OpenJam*")) + glob.glob(os.path.join(base, "*", "*OpenJam*"))
    for r in roots:
        if is_game(r):
            return r
        for exe in glob.glob(os.path.join(r, "**", "nbajam_ofe.exe"), recursive=True)[:20]:
            if is_game(os.path.dirname(exe)):
                return os.path.dirname(exe)
    return ""


_cfg = _load_cfg()
GAME_ROOT = os.environ.get("NBAJAM_GAME") or _cfg.get("game_root") or ""


def set_game_root(path):
    global GAME_ROOT
    GAME_ROOT = path
    cfg = _load_cfg()
    cfg["game_root"] = path
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def ant_file(root=None):
    return os.path.join(root or GAME_ROOT, "data", "xenon", "anim", "bounce.cba")


def ant_source():
    """The stock animation file if the editor has kept one, so indexes never describe an edited copy."""
    f = ant_file()
    return f + ".original" if os.path.exists(f + ".original") else f


INDEX_FILES = ("assets.tsv", "dunk_packages.txt", "tuning.tsv", "dunk_clips.json", "values.sqlite")


def indexes_ready():
    return all(os.path.exists(os.path.join(ANT_OUT, n)) for n in INDEX_FILES)


def check():
    if not is_game(GAME_ROOT):
        return ["game_root is not set to an OpenJam game folder (one containing data\\xenon\\bigs)"]
    return []
