"""Front-end (menu script) tweaks, made by changing operands in place in EA's Apt bytecode.

skip_boot_screens: the boot flow starts with
    ChangeMainScreen(bounce.enum.Screens.BOOTFLOW_LEGAL)      (game.ast, function @0x6d27)
and then goes LEGAL -> LOGO -> (ESRB) -> TITLE_SCREEN. Pointing that first call at
BOOTFLOW_TITLE_SCREEN goes straight to "Press Start". One byte: the constant-pool index.

(Answering the autosave notice automatically needs code inserted into framework.ast; both
attempts crashed the game at front-end load and were dropped. See LEARNINGS.md.)
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from aptfile import Screen  # noqa: E402

GAME_AST = os.path.join("data", "xenon", "fe", "bounce", "game.ast")
FIRST_SCREEN_OPERAND = 0x6D6C  # GETNAMEDMEMBER <n> at 0x6D6B, inside the background-loaded handler
GETNAMEDMEMBER = 0xAF


def _screen(root):
    return Screen(os.path.join(root, GAME_AST))


def _current(s):
    pool = s.pool_at(FIRST_SCREEN_OPERAND)
    i = s.apt[FIRST_SCREEN_OPERAND]
    return (s.constants[pool[i]] if i < len(pool) else None), pool


def boot_screen_state(root):
    """'stock', 'skipped', or 'unknown' (file not the version this was written for)."""
    s = _screen(root)
    if s.apt[FIRST_SCREEN_OPERAND - 1] != GETNAMEDMEMBER:
        return "unknown"
    name, _pool = _current(s)
    return {"BOOTFLOW_LEGAL": "stock", "BOOTFLOW_TITLE_SCREEN": "skipped"}.get(name, "unknown")


def set_skip_boot_screens(root, on):
    state = boot_screen_state(root)
    if state == "unknown":
        raise ValueError("game.ast is not the version this tweak knows; nothing changed")
    if (state == "skipped") == on:
        return False
    path = os.path.join(root, GAME_AST)
    s = _screen(root)
    _name, pool = _current(s)
    want = "BOOTFLOW_TITLE_SCREEN" if on else "BOOTFLOW_LEGAL"
    idx = next(i for i, c in enumerate(pool) if s.constants[c] == want)
    if idx > 0xFF:
        raise ValueError("constant index does not fit in one byte")
    backup = path + ".original"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    s.apt[FIRST_SCREEN_OPERAND] = idx
    tmp = path + ".new"
    s.save(tmp)
    if Screen(tmp).apt != s.apt:
        os.remove(tmp)
        raise RuntimeError("written file did not read back identically")
    os.replace(tmp, path)
    return True
