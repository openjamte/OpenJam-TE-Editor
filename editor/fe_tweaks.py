"""Front-end (menu script) tweaks, made by changing operands in place in EA's Apt bytecode.

skip_boot_screens: the boot flow starts with
    ChangeMainScreen(bounce.enum.Screens.BOOTFLOW_LEGAL)      (game.ast, function @0x6d27)
and then goes LEGAL -> LOGO -> (ESRB) -> TITLE_SCREEN. Pointing that first call at
BOOTFLOW_TITLE_SCREEN goes straight to "Press Start". One byte: the constant-pool index.
"""
import bisect
import os
import struct
import shutil
import sys

import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apt  # noqa: E402
import apt_dump  # noqa: E402

GAME_AST = os.path.join("data", "xenon", "fe", "bounce", "game.ast")
FIRST_SCREEN_OPERAND = 0x6D6C  # GETNAMEDMEMBER <n> at 0x6D6B, inside the background-loaded handler


FRAMEWORK_AST = os.path.join("data", "xenon", "fe", "bounce", "framework", "framework.ast")
AUTOSAVE_TOKEN = "SL_AutoSaveAlwaysOn"
TRC_HANDLER_CODE = 0x9148  # first instruction of TRCManager.HandleTRCDisplayPopup(strPopupName, strMessage, ...)


def autosave_skip_state(root):
    path = os.path.join(root, FRAMEWORK_AST)
    s = apt.Screen(path)
    return "skipped" if AUTOSAVE_TOKEN in s.constants else "stock"


def set_skip_autosave_notice(root, on):
    """Insert at the top of HandleTRCDisplayPopup:

        if (strMessage === "SL_AutoSaveAlwaysOn" || strPopupName === "SL_AutoSaveAlwaysOn") {
            _global.Bounce_TRC.SetPopupOption({strPopupName: strPopupName,
                                               iButtonValue: aButtonValues, iControllerId: 0});
            return;
        }

    which is what CommonPopup does when A is pressed on a TRC popup. Strings are appended
    to the end of the movie and pushed by position (PUSHSTRING), so the constant pools
    are untouched.
    """
    import apt_rewrite
    path = os.path.join(root, FRAMEWORK_AST)
    backup = path + ".original"
    state = autosave_skip_state(root)
    if (state == "skipped") == on:
        return False
    if not on:
        if not os.path.exists(backup):
            raise ValueError("no original framework.ast to restore")
        shutil.copy2(backup, path)
        return True
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    m = apt_rewrite.Movie(backup)
    f = m.function_at(TRC_HANDLER_CODE)
    if f is None or f["code"] != TRC_HANDLER_CODE or f["nparams"] != 8:
        raise ValueError("framework.ast is not the version this tweak knows; nothing changed")

    POOL_OP = 0x8FCC  # the CONSTANTPOOL the handler's class uses
    q, pos, pool = m.pool_at(POOL_OP)
    if m.screen.constants[pool[0]] != "_global":
        raise ValueError("unexpected constant pool; nothing changed")
    names = [AUTOSAVE_TOKEN, "strPopupName", "iButtonValue", "iControllerId", "Bounce_TRC", "SetPopupOption"]
    cidx = m.add_constants(names)
    base = len(pool)
    if base + len(names) > 0xFF:
        raise ValueError("constant pool too large for 8-bit operands")
    P = {n: base + i for i, n in enumerate(names)}
    pool_ext = b"".join(struct.pack(">I", c) for c in cidx)

    # Only instructions the stock menus use thousands of times; the call mirrors
    # CommonPopup: obj; PUSHONE; <_global>; GETNAMEDMEMBER Bounce_TRC; CALLNAMEDMETHODPOP SetPopupOption
    a = apt_rewrite.Asm(TRC_HANDLER_CODE)
    (a.op("PUSHREGISTER", 9).op("PUSHCONST8", P[AUTOSAVE_TOKEN]).op("STRICTEQ").op("BRANCHIFTRUE", "go")
      .op("PUSHREGISTER", 11).op("PUSHCONST8", P[AUTOSAVE_TOKEN]).op("STRICTEQ").op("NOT").op("BRANCHIFTRUE", "skip")
      .label("go")
      .op("PUSHCONST8", P["strPopupName"]).op("PUSHREGISTER", 11)
      .op("PUSHCONST8", P["iButtonValue"]).op("PUSHREGISTER", 10)
      .op("PUSHCONST8", P["iControllerId"]).op("PUSHZERO")
      .op("PUSHBYTE", 3).op("INITOBJECT")
      .op("PUSHONE").op("PUSHVALUEOFVAR", 0).op("GETNAMEDMEMBER", P["Bounce_TRC"])
      .op("CALLNAMEDMETHODPOP", P["SetPopupOption"])
      .op("PUSHUNDEFINED").op("RETURN").pad4().label("skip"))
    code = a.bytes()
    tmp = path + ".new"
    m.apply([(TRC_HANDLER_CODE, code), (pos + 4 * len(pool), pool_ext)], b"", tmp,
            patches={q: len(pool) + len(names)})
    check = apt_rewrite.Movie(tmp)  # full re-parse: pointer map, pools, empty rebuild
    _q, _pos, newpool = check.pool_at(POOL_OP)
    if [check.screen.constants[c] for c in newpool[base:]] != names:
        os.remove(tmp)
        raise RuntimeError("constant pool check failed; nothing changed")
    os.replace(tmp, path)
    return True


def _screen(root):
    return apt.Screen(os.path.join(root, GAME_AST))


def _pool_name(s, at, index):
    pl = apt_dump.pools(s)
    k = bisect.bisect_right([a for a, _ in pl], at) - 1
    return s.constants[pl[k][1][index]], pl[k][1]


def boot_screen_state(root):
    """'stock', 'skipped', or 'unknown' (file not the version this was written for)."""
    s = _screen(root)
    if s.apt[FIRST_SCREEN_OPERAND - 1] != 0xAF:
        return "unknown"
    name, _pool = _pool_name(s, FIRST_SCREEN_OPERAND, s.apt[FIRST_SCREEN_OPERAND])
    return {"BOOTFLOW_LEGAL": "stock", "BOOTFLOW_TITLE_SCREEN": "skipped"}.get(name, "unknown")


def set_skip_boot_screens(root, on):
    state = boot_screen_state(root)
    if state == "unknown":
        raise ValueError("game.ast is not the version this tweak knows; nothing changed")
    if (state == "skipped") == on:
        return False
    path = os.path.join(root, GAME_AST)
    s = _screen(root)
    _name, pool = _pool_name(s, FIRST_SCREEN_OPERAND, s.apt[FIRST_SCREEN_OPERAND])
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
    check = apt.Screen(tmp)
    if check.apt != s.apt:
        os.remove(tmp)
        raise RuntimeError("written file did not read back identically")
    os.replace(tmp, path)
    return True
