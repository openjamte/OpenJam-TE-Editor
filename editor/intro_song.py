"""Set the title-screen ("intro") song of a game folder - the base game or a mod's root - to any
audio file, natively. usage: intro_song.py GAME_ROOT AUDIO_FILE   (or --restore GAME_ROOT)

The title screen plays the title song (segments 0-80 of
data/xenon/audio/music/pathfinder/main_stream.mus, timed by the durations in nbajam.mpf) from
segment 1 on, and only if the database's eatrax row 0 is in its playlist. So: the track goes into
segments 1-80 at their own lengths (music_replace.py; segment 0 is left alone) and the row is
switched on.

Files are replaced, never written in place: a mod's files are hard links shared with the base game
and the other mods. The first time, the originals are kept beside them (main_stream.mus.original
and nbajam.mpf.original as hard links, bounce.db.before-intro as a copy); later runs build from
those, and --restore puts them back.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PF = os.path.join("data", "xenon", "audio", "music", "pathfinder")
DBDIR = os.path.join("data", "xenon", "database")


def _keep(path):
    """The original beside path (a hard link), made once."""
    orig = path + ".original"
    if not os.path.exists(orig):
        os.link(path, orig)
    return orig


def set_title_track_on(root, on=True):
    sys.path.insert(0, HERE)
    from tdb import DB
    db_path = os.path.join(root, DBDIR, "bounce.db")
    backup = db_path + ".before-intro"
    if not os.path.exists(backup):
        shutil.copy2(db_path, backup)
    db = DB(db_path, os.path.join(root, DBDIR, "bounce-meta.xml"))
    t = db.tables["eatrax"]
    field = t.longnames["InPlayList"]
    if t.get(0, field) != (1 if on else 0):
        t.set(0, field, 1 if on else 0)
        db.fix_crcs()
        db.save(db_path + ".tmp")
        os.replace(db_path + ".tmp", db_path)


def set_title_in_saves(saves_root, mod_id, meta, on=True, backup_dir=None):
    """The progress saves keep their own copy of the soundtrack table, and the game reads theirs.
    saves_root: the base game folder (saves live in saves/<mod id>). Each changed save is backed up
    first. Returns how many were changed."""
    sys.path.insert(0, HERE)
    import savefile
    n = 0
    backup_dir = backup_dir or os.path.join(HERE, "..", "save_backups", mod_id)
    for path in savefile.find_saves(saves_root, mod_id):
        ps = savefile.ProgressSave(path, meta)
        t = ps.db.tables["eatrax"]
        field = t.longnames["InPlayList"]
        for r in range(t.count):
            if t.get(r, t.longnames["ID"]) == 0 and t.get(r, field) != (1 if on else 0):
                t.set(r, field, 1 if on else 0)
        if ps.dirty():
            ps.save(backup_dir)
            n += 1
    return n


def set_intro(root, audio, say=print):
    pf = os.path.join(root, PF)
    mus, mpf = os.path.join(pf, "main_stream.mus"), os.path.join(pf, "nbajam.mpf")
    if not os.path.exists(mus) or not os.path.exists(mpf):
        raise RuntimeError(f"no Pathfinder music in {root}")
    mus_orig, mpf_orig = _keep(mus), _keep(mpf)
    say(f"Encoding {os.path.basename(audio)} for {root} ...")
    # The title screen plays the title song from its segment 1 on, one after another (2.6 s each; a
    # log of the game's reads of the file showed it). So the track goes into segments 1-80 at their
    # own lengths (played again to fill them); segment 0 stays the game's own. One long segment
    # instead held up every change of song - and moved, it was played in place of the match music.
    # In this process (the packaged editor has no Python to run it with).
    import contextlib
    import io
    import music_replace
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            music_replace.main([mus_orig, mus + ".new", audio, "1", "80", "--mpf", mpf_orig, mpf + ".new"])
    except SystemExit as ex:
        raise RuntimeError(str(ex.code))
    except subprocess.CalledProcessError as ex:
        raise RuntimeError("couldn't encode %s (%s failed)" % (os.path.basename(audio), os.path.basename(ex.cmd[0])))
    os.replace(mus + ".new", mus)
    os.replace(mpf + ".new", mpf)
    set_title_track_on(root, True)
    say("Done: the title screen plays it (from the next launch).")


def restore(root, say=print):
    pf = os.path.join(root, PF)
    for name in ("main_stream.mus", "nbajam.mpf"):
        p = os.path.join(pf, name)
        if os.path.exists(p + ".original"):
            tmp = p + ".restore"
            if os.path.exists(tmp):
                os.remove(tmp)
            os.link(p + ".original", tmp)
            os.replace(tmp, p)
    db = os.path.join(root, DBDIR, "bounce.db")
    if os.path.exists(db + ".before-intro"):
        shutil.copy2(db + ".before-intro", db + ".tmp")
        os.replace(db + ".tmp", db)
    say("The game's own title music is back.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--saves":   # --saves BASE_ROOT MOD_ID GAME_ROOT: title song on in the saves
        n = set_title_in_saves(a[1], a[2], os.path.join(a[3], DBDIR, "bounce-meta.xml"))
        print(f"{n} save(s) changed")
    elif a and a[0] == "--restore":
        restore(a[1])
    else:
        set_intro(a[0], a[1])
