"""Start the editor: find the game, build the gameplay indexes on first run, open the window.

This is the exe's entry point; Editor.bat runs it too. Errors go to editor.log in the
settings folder (%APPDATA%\\NBAJamOFETools for the exe).
"""
import os
import sys
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "editor"))
import paths  # noqa: E402

TITLE = "OpenJam TE Editor"
LOG = os.path.join(paths.USER_DIR, "editor.log")


def log_error(where):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("== %s\n%s\n" % (where, traceback.format_exc()))


def pick_game(root):
    found = paths.GAME_ROOT if paths.is_game(paths.GAME_ROOT) else paths.find_game()
    if found:
        return found
    messagebox.showinfo(TITLE, "Couldn't find your OpenJam game folder.\n\n"
                        "Pick the folder that contains nbajam_ofe.exe and data\\ "
                        "(OpenJam's Mod Manager must have unpacked the game first).", parent=root)
    while True:
        d = filedialog.askdirectory(title="OpenJam game folder (with nbajam_ofe.exe)", parent=root)
        if not d:
            return ""
        d = os.path.normpath(d)
        if paths.is_game(d):
            return d
        if not messagebox.askretrycancel(TITLE, "That folder doesn't have data\\xenon\\bigs\\attribdb_big.ast.\n"
                                         "Pick the OpenJam game folder.", parent=root):
            return ""


def build_indexes(root):
    """Run the index build in a thread behind a small progress window. True on success."""
    import build_indexes
    win = tk.Toplevel(root)
    win.title(TITLE)
    win.resizable(False, False)
    ttk.Label(win, text="First run: reading the game's animation and gameplay file.\n"
              "This takes a minute or two and only happens once.", justify="left").pack(padx=20, pady=(16, 8))
    step = ttk.Label(win, text="Starting...")
    step.pack(padx=20, anchor="w")
    bar = ttk.Progressbar(win, mode="indeterminate", length=360)
    bar.pack(padx=20, pady=16)
    bar.start(12)
    result = {}
    messages = []

    def work():
        try:
            big = build_indexes.build(log=messages.append)
            if paths.FROZEN and os.path.exists(big):
                os.remove(big)  # 48 MB intermediate the editor never reads
            result["ok"] = True
        except Exception as ex:  # shown below
            log_error("index build")
            result["error"] = ex

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        if messages:
            step.config(text=messages[-1])
        root.update()
        t.join(0.05)
    bar.stop()
    win.destroy()
    if "error" in result:
        messagebox.showerror(TITLE, "Couldn't build the gameplay indexes:\n%s\n\n"
                             "The Gameplay & Animation tab won't work until this succeeds.\n"
                             "Details: %s" % (result["error"], LOG))
        return False
    return True


def main():
    boot = tk.Tk()
    boot.withdraw()
    game = pick_game(boot)
    if not game:
        boot.destroy()
        return
    if game != paths.GAME_ROOT or not os.path.exists(paths.CONFIG):
        paths.set_game_root(game)
    if not paths.indexes_ready():
        build_indexes(boot)
    boot.destroy()
    import player_editor  # reads paths.GAME_ROOT at import
    player_editor.App().mainloop()


def selftest(out_path):
    """NBAJamEditor.exe --selftest OUT.txt: open everything read-only, write what worked."""
    lines = []

    def check(label, fn):
        try:
            lines.append("ok    %s: %s" % (label, fn()))
        except Exception:
            lines.append("FAIL  %s\n%s" % (label, traceback.format_exc()))

    check("game folder", lambda: paths.GAME_ROOT if paths.is_game(paths.GAME_ROOT) else paths.find_game())
    check("indexes", paths.indexes_ready)
    import player_editor
    import textures
    import fe_tweaks
    import savefile
    from PIL import ImageTk
    app = player_editor.App()
    app.withdraw()

    def load():
        app.target.current(0)
        app.load()
        app.update()
        return "%s | ant=%s rules=%s" % (app.status.cget("text"), app.ant is not None, app.ruleset is not None)
    check("editor load", load)
    root = paths.GAME_ROOT

    def tex():
        ta = textures.TexArchive(os.path.join(root, "data", "xenon", "bigs", "ge_player_big.ast"))
        img = ta.image(ta.textures[0][1])
        ImageTk.PhotoImage(img, master=app)
        return "%d textures, first %s %s" % (len(ta.textures), ta.textures[0][0], img.size)
    check("textures", tex)
    check("boot screens", lambda: fe_tweaks.boot_screen_state(root))

    def saves():
        found = savefile.find_saves(root, "base")
        if not found:
            return "no saves"
        s = savefile.ProgressSave(found[0], os.path.join(root, player_editor.DB_REL, "bounce-meta.xml"))
        return "%d save(s), first opened (%s)" % (len(found), type(s).__name__)
    check("saves", saves)
    check("dunk choosers", lambda: "%d clips" % len(app.ant.dunk_clips))

    def animations():
        import os as _os
        import player_viewer_html
        a = app.animations
        a.load()
        three = _os.path.exists(_os.path.join(player_viewer_html.DEFAULT_THREE, "build", "three.module.min.js"))
        return "%d clips, %d heads, three.js %s" % (len(a.names), len(a.player["values"]), "found" if three else "MISSING")
    check("animations", animations)

    def patches():
        import tempfile
        import jampatch
        import patch_window  # noqa: F401  (bundled?)
        out = os.path.join(tempfile.mkdtemp(), "selftest" + jampatch.EXT)
        try:
            m = jampatch.export_edits(root, out, {"name": "selftest"}, log=lambda s: None)
        except ValueError:
            return "no saved edits to export"
        rep = jampatch.apply_patch(out, root, dry=True)
        return "exported %d change(s); dry run here: %d applied, %d skipped" % (
            len(m["ops"]), len(rep.lines), len(rep.skipped))
    check("patches", patches)
    app.destroy()
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2])
        sys.exit(0)
    try:
        main()
    except Exception:
        log_error("start-up")
        messagebox.showerror(TITLE, "The editor hit an error and has to close.\nDetails: " + LOG)
