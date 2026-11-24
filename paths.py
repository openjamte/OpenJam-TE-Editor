"""Where things are. Set them in config.json (copy config.example.json) or with environment variables.

    game_root      the OpenJam game folder (the one with nbajam_ofe.exe and data\\)   NBAJAM_GAME
    openjam_tools  the tools\\ folder of a clone of https://github.com/GTTeancum/OpenJam  OPENJAM_TOOLS

Importing this module also puts OpenJam's tools folder on sys.path, because the editor
reuses its archive (ast_repack), texture (ast_textures) and menu-script (apt) code.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
_cfg_path = os.path.join(ROOT, "config.json")
_cfg = json.load(open(_cfg_path, encoding="utf-8")) if os.path.exists(_cfg_path) else {}

GAME_ROOT = os.environ.get("NBAJAM_GAME") or _cfg.get("game_root") or ""
OPENJAM_TOOLS = os.environ.get("OPENJAM_TOOLS") or _cfg.get("openjam_tools") or ""

ATTRIB_NAMES = os.path.join(ROOT, "data", "attrib_names.txt")
ANT_OUT = os.path.join(ROOT, "ant", "out")


def ant_file(root=None):
    return os.path.join(root or GAME_ROOT, "data", "xenon", "anim", "bounce.cba")


def ant_source():
    """The stock animation file if the editor has kept one, so indexes never describe an edited copy."""
    f = ant_file()
    return f + ".original" if os.path.exists(f + ".original") else f


def check():
    problems = []
    if not GAME_ROOT or not os.path.exists(os.path.join(GAME_ROOT, "data")):
        problems.append("game_root is not set to an OpenJam game folder (one containing data\\)")
    if not OPENJAM_TOOLS or not os.path.exists(os.path.join(OPENJAM_TOOLS, "ast_repack.py")):
        problems.append("openjam_tools is not set to OpenJam's tools folder (one containing ast_repack.py)")
    return problems


if OPENJAM_TOOLS and OPENJAM_TOOLS not in sys.path:
    sys.path.insert(0, OPENJAM_TOOLS)
