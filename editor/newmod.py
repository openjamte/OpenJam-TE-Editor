"""Start a new mod from the base game: a mod folder that is the base game as it is now.

    python newmod.py ID "Name"        (mods/ID, saves in saves/ID, listed in mods.list)

The files are hard links to the base game's (no disk space; every tool writes a new file and
swaps it in, so changing the mod never changes the base game). Laid out like the mod manager's:
mod.txt, saves.path (../../saves/ID), and a line in the base game's mods.list (LT+Y on the main
menu, or --game_data_root=<the folder>, picks it). The stock copies (*.original) come too - the
restore and music tools build from them; other backups (*.before-*) and the
player's own folders (mods, saves, logs, cache, the program) are not copied.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

SKIP_DIRS = {"mods", "saves", "logs", "cache", "ui", "metadata"}
SKIP_EXT = (".exe", ".dll", ".pdb", ".log", ".toml", ".bak", ".tmp", ".new")


def create(game, mod_id, name, say=print):
    dst = os.path.join(game, "mods", mod_id)
    if os.path.exists(dst):
        raise FileExistsError("%s already exists" % dst)
    n = 0
    for root, dirs, files in os.walk(game):
        rel = os.path.relpath(root, game)
        top = rel.split(os.sep)[0]
        if top in SKIP_DIRS:
            dirs[:] = []
            continue
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in files:
            if f.endswith(SKIP_EXT) or ".before-" in f or f in ("mods.list", "saves.path", "manager.log",
                                                                  "NBA JAM Mod Manager.exe"):
                continue
            os.link(os.path.join(root, f), os.path.join(dst, rel, f))
            n += 1
    with open(os.path.join(dst, "mod.txt"), "w", encoding="utf-8") as f:
        f.write("id = %s\nname = %s\nversion = \nauthor = \nfiles = %d\n" % (mod_id, name, n))
    with open(os.path.join(dst, "saves.path"), "w", encoding="utf-8") as f:
        f.write("../../saves/%s" % mod_id)
    os.makedirs(os.path.join(game, "saves", mod_id), exist_ok=True)
    # list it (a new file swapped in)
    ml = os.path.join(game, "mods.list")
    lines = open(ml, encoding="utf-8").read().splitlines() if os.path.exists(ml) else []
    entry = "mod %s\t%s\t%s\t\t\t%d" % (mod_id, dst.replace("/", "\\"), name, n)
    lines = [l for l in lines if not l.startswith("mod %s\t" % mod_id)]
    last_mod = max([i for i, l in enumerate(lines) if l.startswith("mod ")], default=len(lines) - 1)
    lines.insert(last_mod + 1, entry)
    with open(ml + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(ml + ".tmp", ml)
    say("New mod %s (%d files, hard links) -> %s" % (name, n, dst))
    return dst


if __name__ == "__main__":
    import player_editor as pe
    create(pe.GAME, sys.argv[1], sys.argv[2])
