"""Build the indexes the Gameplay & Animation tab needs, from YOUR copy of the game.

Reads data/xenon/anim/bounce.cba (or bounce.cba.original if the editor has made one) and
writes ant/out (or %APPDATA%\\NBAJamOFETools\\ant\\out for the exe): the asset list, dunk
package tree, tuning report, dunk clip index and a SQLite database of every numeric value.
Takes a minute or two; nothing in the game folder is changed.
"""
import contextlib
import io
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import paths  # noqa: E402

STEPS = ("report.py", "make_dunk_index.py", "make_values_db.py")


def build(log=print):
    problems = paths.check()
    if problems:
        raise RuntimeError("; ".join(problems))
    os.makedirs(paths.ANT_OUT, exist_ok=True)
    if paths.ANT_SCRIPTS not in sys.path:
        sys.path.insert(0, paths.ANT_SCRIPTS)
    for n, step in enumerate(STEPS, 1):
        log("Step %d of %d: %s" % (n, len(STEPS), step))
        buf = io.StringIO()  # the scripts print progress; a windowed exe has no console
        with contextlib.redirect_stdout(buf):
            runpy.run_path(os.path.join(paths.ANT_SCRIPTS, step), run_name="__main__")
    # the full text dump is only an intermediate; the editor reads values.sqlite
    big = os.path.join(paths.ANT_OUT, "all_values.tsv")
    return big


if __name__ == "__main__":
    big = build()
    print("done. (%s is a %d MB full dump you can search or delete)" % (big, os.path.getsize(big) // 2**20))
