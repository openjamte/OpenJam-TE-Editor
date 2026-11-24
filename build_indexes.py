"""Build the indexes the Gameplay & Animation tab needs, from YOUR copy of the game.

Reads data/xenon/anim/bounce.cba (or bounce.cba.original if the editor has made one) and
writes ant/out/: the asset list, dunk package tree, tuning report, dunk clip index and a
SQLite database of every numeric value. Takes a minute or two; nothing in the game folder
is changed.
"""
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import paths  # noqa: E402

problems = paths.check()
if problems:
    sys.exit("Fix config.json first:\n  - " + "\n  - ".join(problems))
os.makedirs(paths.ANT_OUT, exist_ok=True)
scripts = os.path.join(ROOT, "ant", "scripts")
sys.path.insert(0, scripts)
for step in ("report.py", "make_dunk_index.py", "make_values_db.py"):
    print("==", step)
    runpy.run_path(os.path.join(scripts, step), run_name="__main__")
big = os.path.join(paths.ANT_OUT, "all_values.tsv")
print("done. (%s is a %d MB full dump you can search or delete)" % (big, os.path.getsize(big) // 2**20))
