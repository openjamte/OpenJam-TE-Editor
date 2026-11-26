"""Front-end (menu script) tweaks, made by changing operands in place in EA's Apt bytecode.

skip_boot_screens: the boot flow starts with
    ChangeMainScreen(bounce.enum.Screens.BOOTFLOW_LEGAL)      (game.ast, function @0x6d27)
and then goes LEGAL -> LOGO -> (ESRB) -> TITLE_SCREEN. Pointing that first call at
BOOTFLOW_TITLE_SCREEN goes straight to "Press Start". One byte: the constant-pool index.

any_button_starts: the title screen's input handler (titlescreen.ast, function @0x6db) is
    if (KeyCode === cafe.enum.Input.CODE_START) { accept: sound, remember the pad, go on }
    else { pass the key to the default handler }
and the "else" is one BRANCHALWAYS +94 at 0x728. A distance of 0 falls through into the
accept path, so any button starts. Four bytes: the branch's operand.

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


TITLE_AST = os.path.join("data", "xenon", "fe", "bounce", "screens", "bootflow", "titlescreen.ast")
ANY_BUTTON_BRANCH = 0x728          # BRANCHALWAYS (0x99), 3 pad bytes, big-endian int32 distance
ANY_BUTTON_OPERAND = ANY_BUTTON_BRANCH + 4
STOCK_DISTANCE = 94


def any_button_state(root):
    """'stock', 'any', or 'unknown' (file not the version this was written for)."""
    s = Screen(os.path.join(root, TITLE_AST))
    if s.apt[ANY_BUTTON_BRANCH] != 0x99 or s.apt[ANY_BUTTON_BRANCH - 7] != 0x9D:
        return "unknown"
    d = int.from_bytes(s.apt[ANY_BUTTON_OPERAND:ANY_BUTTON_OPERAND + 4], "big")
    return {STOCK_DISTANCE: "stock", 0: "any"}.get(d, "unknown")


def set_any_button_starts(root, on):
    state = any_button_state(root)
    if state == "unknown":
        raise ValueError("titlescreen.ast is not the version this tweak knows; nothing changed")
    if (state == "any") == on:
        return False
    path = os.path.join(root, TITLE_AST)
    s = Screen(path)
    backup = path + ".original"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    s.apt[ANY_BUTTON_OPERAND:ANY_BUTTON_OPERAND + 4] = (0 if on else STOCK_DISTANCE).to_bytes(4, "big")
    tmp = path + ".new"
    s.save(tmp)
    if Screen(tmp).apt != s.apt:
        os.remove(tmp)
        raise RuntimeError("written file did not read back identically")
    os.replace(tmp, path)
    return True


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


# --------------------------------------------------------------------------------------
# Number tweaks: timings that are immediate operands (PUSHBYTE u8 / PUSHSHORT big-endian
# u16), changed in place so the file keeps its size.

PUSHBYTE, PUSHSHORT = 0xB5, 0xB6
_SCREENS = os.path.join("data", "xenon", "fe", "bounce", "screens")

# (file, offset of the push, opcode, stock value, fast value, what it is)
FAST_POSTGAME = [
    (os.path.join(_SCREENS, "ingame", "matchrewards.ast"), 0x2563, PUSHSHORT, 200, 50,
     "MatchRewards.NEXT_REWARD_ROW_DELAY_DURATION (ms between reward rows)"),
    (os.path.join(_SCREENS, "ingame", "matchrewards.ast"), 0x2572, PUSHSHORT, 500, 100,
     "MatchRewards.CURRENT_POINT_START_DELAY_DURATION (ms before points count up)"),
    (os.path.join(_SCREENS, "ingame", "matchrewards.ast"), 0x257A, PUSHBYTE, 30, 8,
     "MatchRewards.TOTAL_ADDED_TEXT_COUNT_ANIM_FRAMES_DURATION (frames)"),
    (os.path.join(_SCREENS, "ingame", "matchrewards.ast"), 0x2581, PUSHBYTE, 60, 15,
     "MatchRewards.CURRENT_POINT_TEXT_COUNT_ANIM_FRAMES_DURATION (frames)"),
    (os.path.join(_SCREENS, "ingame", "highlights.ast"), 0x0599, PUSHBYTE, 10, 5,
     "Highlights.HIGHLIGHT_LENGTH_SEC (replay length, s)"),
    (os.path.join(_SCREENS, "ingame", "highlights.ast"), 0x05A0, PUSHSHORT, 200, 50,
     "Highlights.PLAY_HIGHLIGHT_INTERVAL_DELAY (ms)"),
    (os.path.join(_SCREENS, "menus", "endofgamemenu.ast"), 0x0DD2, PUSHSHORT, 500, 100,
     "EndOfGameMenu m_AdvanceTimer after Rematch (ms)"),
    (os.path.join(_SCREENS, "menus", "endofgamemenu.ast"), 0x0EBE, PUSHSHORT, 500, 100,
     "EndOfGameMenu m_AdvanceTimer after the other choice (ms)"),
]


# Menu navigation. Units: cafe.utility.Tween durations are ms (the LERP adds
# MovieUtil.FrameSpeed = 16 per frame and divides by Duration, so never 0); the
# ion.manager.Animator that ScreenTitle uses counts frames (elapsed_ += 1 per frame).
_FE = os.path.join("data", "xenon", "fe", "bounce")
_PARTS_POD = os.path.join(_FE, "parts", "linelookpod.ast")
_COMP_POD = os.path.join(_FE, "components", "linelookpod.ast")
FAST_MENUS = [
    (os.path.join(_FE, "game.ast"), 0x5228, PUSHSHORT, 250, 100,
     "bounce.screens.BaseScreen.TRANSITION_IN_ANIM_DURATION (ms, every menu screen's zoom/fade in)"),
    (os.path.join(_FE, "game.ast"), 0x524B, PUSHSHORT, 250, 100,
     "bounce.screens.BaseScreen.TRANSITION_OUT_ANIM_DURATION (ms, every menu screen's zoom/fade out)"),
    (_COMP_POD, 0x6250, PUSHBYTE, 50, 20,
     "Menu.MENU_ITEM_TEXT_FADE_IN_DELAY (ms per row, text menus cascade in)"),
    (_COMP_POD, 0x6257, PUSHBYTE, 70, 30,
     "Menu.MENU_ITEM_ICON_FADE_IN_DELAY (ms per icon, icon menus cascade in)"),
    (_PARTS_POD, 0xABA3, PUSHSHORT, 300, 120,
     "MenuItem.FADE_IN_ANIM_DURATION (ms, each text row's fade-in)"),
    (_PARTS_POD, 0xA106, PUSHSHORT, 300, 120,
     "Menu.MenuIcon.FADE_IN_ANIM_DURATION (ms, each icon's fade-in)"),
    (_PARTS_POD, 0x9864, PUSHSHORT, 500, 200,
     "JamLogo.FADE_IN_ANIM_DURATION (ms, main-menu logo fade-in)"),
    (_PARTS_POD, 0xC961, PUSHBYTE, 15, 6,
     "ScreenTitle.TWEEN_TIME (frames, screen-title letters / star flare)"),
    (_PARTS_POD, 0xC970, PUSHBYTE, 60, 24,
     "ScreenTitle.BLUE_BAR_TWEEN_TIME (frames, screen-title blue bar)"),
    (os.path.join(_FE, "screens", "playnow", "profileselect.ast"), 0x4C0E, PUSHSHORT, 200, 80,
     "ProfileSelect.CONTROLLER_SLIDE_DURATION (ms, controller icon slides left/right)"),
]


def _read_push(apt, at, op):
    if apt[at] != op:
        return None
    return apt[at + 1] if op == PUSHBYTE else int.from_bytes(apt[at + 1:at + 3], "big")


def numbers_state(root, table):
    """'stock', 'on', or 'unknown' (a file isn't the version this was written for, or mixed)."""
    seen = set()
    cache = {}
    for rel, at, op, stock, fast, _what in table:
        if rel not in cache:
            cache[rel] = Screen(os.path.join(root, rel)).apt
        v = _read_push(cache[rel], at, op)
        seen.add("stock" if v == stock else "on" if v == fast else "unknown")
    return seen.pop() if len(seen) == 1 else "unknown"


def set_numbers(root, table, on):
    state = numbers_state(root, table)
    if state == "unknown":
        raise ValueError("these menu files aren't the version this tweak knows; nothing changed")
    if (state == "on") == on:
        return False
    by_file = {}
    for rel, at, op, stock, fast, _what in table:
        by_file.setdefault(rel, []).append((at, op, fast if on else stock))
    staged = []
    try:
        for rel, edits in by_file.items():
            path = os.path.join(root, rel)
            s = Screen(path)
            for at, op, value in edits:
                if op == PUSHBYTE:
                    s.apt[at + 1] = value
                else:
                    s.apt[at + 1:at + 3] = value.to_bytes(2, "big")
            tmp = path + ".new"
            s.save(tmp)
            if Screen(tmp).apt != s.apt:
                raise RuntimeError("%s did not read back identically" % rel)
            staged.append((path, tmp))
    except Exception:
        for _p, tmp in staged:
            os.remove(tmp)
        raise
    for path, tmp in staged:
        backup = path + ".original"
        if not os.path.exists(backup):
            shutil.copy2(path, backup)
        os.replace(tmp, path)
    return True

# MovieUtil.FrameSpeed: the milliseconds each frame adds to every menu tween, delay and
# timer (main.ast). Doubling it runs all of them at twice the speed, including in-game
# overlays built on the same classes.
TURBO_MENUS = [
    (os.path.join("data", "xenon", "fe", "main.ast"), 0x1024D, PUSHBYTE, 16, 32,
     "MovieUtil.FrameSpeed (ms per frame for every menu tween/timer)"),
]
