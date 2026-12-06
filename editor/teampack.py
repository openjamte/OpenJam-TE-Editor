"""Share one team at a time: export a team (players, their looks, uniforms, team art, announcer
calls) from the game or a mod to a folder you can edit by hand, and import teams into any
game/mod - into an empty team slot, or in place of a team.

    python teampack.py export ROOT TEAM_ID OUT_FOLDER_OR.jamteam [--game-players | --game-players-same]
    python teampack.py import ROOT PACK [PACK ...] [--over TEAM_ID] [--auto-room] [--dry-run]
    python teampack.py room ROOT          (empty team slots, and who could make room)
    python teampack.py new OUT "City" "Name" SHORT "#PRIMARY" "#SECONDARY" "Player, New Name=Player" [LOGO]
                                         (a new team folder: art and jerseys made from the colours
                                          and logo, players the game has or new ones based on them)

ROOT is the base game folder or a mod's root. A PACK is a team folder, a .jamteam (the same
folder zipped) or a folder of those.

A team folder:
  team.json            the team and its players in plain words - edit freely
  art/*.png            scoreboard plate, small logo, "... WINS!", intro LED panel, intro logo
  uniforms/*.png       jerseys and shoes (several players can share one file)
  players/<name>/*.png each player's head and body pictures
  A player can be the game's own: "game_player": "patrick_ewing" takes that model's body, head,
  head scale and face / body / shoes pictures from the game the team goes into; anything the
  pack gives itself ("model" fields, pictures in "uniforms") overrides those, one by one.
  A picture the base game already has is named instead of copied: "game:player_home_shoes"
  (a texture of data/xenon/bigs/ge_player_big.ast, or of dlc_textures/ beside data/); import
  reads it from the game it goes into.
  sounds/*.wav         announcer calls for this team (optional): list them in team.json "sounds"
                       under team_select, intro_home, intro_away, tip_off, up_by, down_by, won,
                       lost - several files for one situation take turns (any format ffmpeg reads)
Pictures may be any size: they're fitted to the slot they go in. Colours are "#RRGGBB".

How a team fits (the game can't add players or models, only reuse them): each player needs a
player-table row and a player model no one else shows, and each picture a texture slot no one
else shows. An import over a team reuses that team's rows, models and textures. Into an empty
slot (or when a team is bigger than the one it replaces) room comes from players nobody plays
as: the Roswell aliens first, then the JAMbots, then hidden players (team 99), then mascots -
like the Legends mod, which hid the old rosters for its legends. They're taken out of the game.
Shared things are never changed: a texture another visible player uses is left alone.

Files are written new and swapped in (mods hard-link the base game's files); the first change
keeps the original beside it (.original). The mod's progress saves get the team rows too (the
game reads their copy of the team table).
"""
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

FORMAT = "jamteam/2"
BIGS = os.path.join("data", "xenon", "bigs")
PLAYER_TEX = os.path.join(BIGS, "ge_player_big.ast")
HUD_TEX = os.path.join(BIGS, "ge_hud_big.ast")
ART = {"scoreboard": "SCORE_TEAM_{S}_TEX", "logo": "{S}_LOGO_TEX", "wins": "TEAM_WINS_{S}_TEX",
       "intro_panel": "INTRO_TEAM_BG_{S}_DIF", "intro_logo": "INTRO_LOGO_{S}_DIF"}
SLOTS = {"Jersey": "jersey", "Shoes": "shoes", "Head": "head", "Body": "body"}
SOUNDS = {"team_select": "FE_TEAM", "intro_home": "INTRO_HOME", "intro_away": "INTRO_AWAY",
          "tip_off": "TS_TIP_OFF", "up_by": "TS_UP_BY", "down_by": "TS_DOWN_BY",
          "won": "EOG_WON_TS", "lost": "EOG_LOST_TS"}
# Announcer sets that aren't an NBA city's (SpeechID: line code).
SPECIAL_SPEECH = {37: "DMC", 38: "REP", 39: "STK", 40: "MAS", 53: "BOY"}
COLOURS = ("PrimaryColour", "SecondaryColour")
# The abbreviation names the team's asset files: a team keeps its slot's (with one the game has
# no files for, a match never finishes loading).
# AssetID picks the team's other art (the logo panel behind players on the pause screen...): a
# team keeps its slot's, unless another team shares it (then it follows the art set).
# Category and Division are the slot's too: NBA slots (0-29) are Category 0 in a division, the
# extra slots Category 2 / Division 6 - shown on team select's second page (RB, More Teams). An
# extra slot made Category 0 sits in the NBA grid, and choosing it crashes the game (the extra
# slots have no team card, button or mini logo - TMCP / TMBT / TMMI - which the NBA grid loads).
SKIP_TEAM = {"ID", "RenderAssetID", "Abbreviation", "AssetID", "Category", "Division"}
SKIP_PLAYER = {"ID", "Deleted", "TeamId", "AttribKey", "ReflectionKey"}
DONORS = [("Roswell alien", lambda key, team: key.startswith("roswell")),
          ("JAMbot", lambda key, team: key.startswith("jambot")),
          ("hidden player", lambda key, team: team == 99),
          ("mascot", lambda key, team: key.startswith("mascot"))]


def _pe():
    import player_editor
    return player_editor


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "player"


def art_sets(hud_names=None):
    """{art set number (RenderAssetID): name} - set n is the base game's team n's abbreviation
    (also for the teams EA cut, which draw with set 0: their own sets - ADI, ESPN... - are spare).
    With hud_names, only sets the HUD archive has pictures for."""
    pe = _pe()
    r = pe.Roster(pe.GAME)
    out = {}
    for row in r.tm.t.rows():
        tid, s = r.tm.get(row, "ID"), str(r.tm.get(row, "Abbreviation")).upper()
        if hud_names is None or ("score_team_%s_tex" % s.lower()) in hud_names:
            out[tid] = s
    return out


def speech_codes():
    """{SpeechID: announcer line code}: the NBA teams' from the base game, and the special ones."""
    pe = _pe()
    r = pe.Roster(pe.GAME)
    out = dict(SPECIAL_SPEECH)
    for row in r.tm.t.rows():
        if r.tm.get(row, "ID") < 30:
            out[r.tm.get(row, "SpeechID")] = str(r.tm.get(row, "Abbreviation")).upper()
    return out


def all_models(m):
    """{model name: layout offset} for every player model, reflections (_r) included."""
    pe = _pe()
    out = {}
    for _k, t, _s, off in m.v.exports:
        if t != pe.T_COLL:
            continue
        key, ck = struct.unpack_from(">II", m.v.vlt, off)
        if ck == pe.PLAYER_CLASS:
            lay = m.v.ptr.get(off + 0x1C)
            if lay is not None:
                out[m.v.n(key)] = lay
    return out


ROSTER_UPDATE = "rend_roster_update_big.ast"


def game_names(root):
    """Names the game itself uses, for hashes our names list doesn't know: every player's model
    (AttribKey, ReflectionKey) in this game/mod's database and the base game's, and every
    texture entry of the player archive and the roster update."""
    from bgfa import Archive
    pe = _pe()
    out = set()
    for r_root in {root, pe.GAME}:
        try:
            r = pe.Roster(r_root)
        except Exception:
            continue
        for x in r.p.t.rows():
            for f in ("AttribKey", "ReflectionKey"):
                v = str(r.p.get(x, f)).strip().lower()
                if v:
                    out.add(v)
    for path in (os.path.join(root, PLAYER_TEX), os.path.join(root, ROSTER_UPDATE)):
        if os.path.exists(path):
            out.update(e["name"].lower() for e in Archive(path).entries)
    return out


def learn_names(m, root):
    """Teach a Model the game's own names (see game_names) and index it again."""
    from vlthash import hash32
    pe = _pe()
    new = {hash32(n): n for n in game_names(root)}
    added = {h: n for h, n in new.items() if h not in m.v.names}
    if not added:
        return
    m.v.names.update(added)
    m.players = {}
    for _k, t, _s, off in m.v.exports:
        if t != pe.T_COLL:
            continue
        key, ck = struct.unpack_from(">II", m.v.vlt, off)
        if ck == pe.PLAYER_CLASS:
            lay = m.v.ptr.get(off + 0x1C)
            name = m.v.n(key)
            if lay is not None and not name.endswith("_r"):
                m.players[name] = lay
    if hasattr(m, "coll_off"):
        del m.coll_off


class ModelFile:
    """The ATTRIBDB the game builds players from: a mod's roster update carries its own copy
    (entry ATTRIBDB_BIG of rend_roster_update_big.ast beside data/), and then that one is used;
    otherwise data/xenon/bigs/attribdb_big.ast."""

    def __init__(self, root):
        pe = _pe()
        self.ru = os.path.join(root, ROSTER_UPDATE)
        self.tmp = None
        if os.path.exists(self.ru):
            from bgfa import Archive
            a = Archive(self.ru)
            if a.entries and a.entries[0]["name"].upper() == "ATTRIBDB_BIG":
                self.tmp = tempfile.mkdtemp(prefix="teampack_ru_")
                path = os.path.join(self.tmp, "attribdb_big.ast")
                open(path, "wb").write(a.read(a.entries[0]))
                self.m = pe.Model(path)
                learn_names(self.m, root)
                return
        self.m = pe.Model(os.path.join(root, pe.REL))
        learn_names(self.m, root)

    def save(self):
        if not self.m.dirty():
            return
        self.m.save()
        if self.tmp:
            from bgfa import Archive
            if not os.path.exists(self.ru + ".original"):
                os.link(self.ru, self.ru + ".original")
            Archive(self.ru).write(self.ru + ".new", {0: open(self.m.ast_path, "rb").read()})
            os.replace(self.ru + ".new", self.ru)


def tex_index(ta):
    return {n.lower(): (i, w, h, f) for n, i, w, h, f in ta.textures}


def png_bytes(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def to_entry(img, target_blob, w, h):
    """A picture as the texture entry it replaces wants it (size and format)."""
    import textures
    from PIL import Image
    img = img.convert("RGBA")
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    return textures.replacement(target_blob, img)


def same_picture(img, blob):
    import textures
    try:
        y = textures.to_image(blob).convert("RGBA")
    except Exception:
        return False
    return same_image(img, y)


def _tex_image(blob):
    import textures
    return textures.to_image(blob).convert("RGBA")


def same_image(a, b):
    """Two pictures alike (re-encoding a texture changes its bytes a little, not this)."""
    import numpy as np
    if a is None or b is None or a.size != b.size:
        return False
    x = np.asarray(a.convert("RGBA"), dtype=np.int16)
    return float(np.abs(x - np.asarray(b.convert("RGBA"), dtype=np.int16)).mean()) < 1.5


GAME_REF = "game:"


class Pictures:
    """A game/mod's player pictures by texture name, where the game finds them: OpenJam's DLC
    faces (dlc_textures/<name>.dds, the mod's then the base game's; not the classic arcade
    heads) first, then the roster update's own textures (entries of rend_roster_update_big.ast),
    then ge_player_big.ast."""

    def __init__(self, root, ta=None):
        import textures
        pe = _pe()
        self.dirs = [os.path.join(root, "dlc_textures"), os.path.join(pe.GAME, "dlc_textures")]
        # the classic arcade heads (classic.py) are a switch on top of the faces, not the faces:
        # a team pack carries, and an import copies, the game's own photo
        import classic
        self.classic = set(classic.texture_names())
        self.ta = ta or textures.TexArchive(os.path.join(root, PLAYER_TEX))
        self.idx = tex_index(self.ta)
        self.ru, self.ru_entries = None, {}
        ru = os.path.join(root, ROSTER_UPDATE)
        if os.path.exists(ru):
            from bgfa import Archive
            self.ru = Archive(ru)
            self.ru_entries = {e["name"].lower(): e for e in self.ru.entries
                               if e["name"].upper() != "ATTRIBDB_BIG" and not e["name"].upper().startswith("PLSH")}

    def _dds(self, name):
        if name.lower() in self.classic:
            return None
        for d in self.dirs:
            f = os.path.join(d, name.lower() + ".dds")
            if os.path.exists(f):
                return f
        return None

    def has(self, name):
        n = name.lower()
        return bool(self._dds(n)) or n in self.ru_entries or n in self.idx

    def picture(self, name):
        import attribdb_io
        import textures
        from PIL import Image
        n = name.lower()
        f = self._dds(n)
        if f:
            return Image.open(f).convert("RGBA")
        if n in self.ru_entries:
            return _tex_image(attribdb_io.read_entry(self.ru, self.ru_entries[n]))
        if n in self.idx:
            return textures.to_image(self.ta.blob(self.idx[n][0])).convert("RGBA")
        return None


FE_TEX = os.path.join(BIGS, "fecro_big.ast")


def stock_names():
    """{player ID: last name} in the base game."""
    pe = _pe()
    r = pe.Roster(pe.GAME)
    return {r.p.get(x, "ID"): str(r.p.get(x, "LastName")).strip() for x in r.p.t.rows()}


def stock_keys():
    """{player ID: model name} in the base game - the HUD's name picture for a player number is
    <that model>_NAME_TEX."""
    pe = _pe()
    r = pe.Roster(pe.GAME)
    return {r.p.get(x, "ID"): str(r.p.get(x, "AttribKey")).lower() for x in r.p.t.rows()}


class Faces:
    """A game/mod's player portraits (PLSH_<number>, front end) and name pictures
    (<model>_NAME_TEX, HUD): the roster update's own first, then fecro_big / ge_hud_big."""

    def __init__(self, root):
        import textures
        self.fe = textures.TexArchive(os.path.join(root, FE_TEX))
        self.fen = tex_index(self.fe)
        self.hud = textures.TexArchive(os.path.join(root, HUD_TEX))
        self.hudn = tex_index(self.hud)
        self.ru = Pictures.__new__(Pictures)
        self.ru.ru, self.ru.ru_entries = None, {}
        ru = os.path.join(root, ROSTER_UPDATE)
        if os.path.exists(ru):
            from bgfa import Archive
            self.ru.ru = Archive(ru)
            self.ru.ru_entries = {e["name"].lower(): e for e in self.ru.ru.entries}

    def _get(self, name, ta, idx):
        import attribdb_io
        n = name.lower()
        if n in self.ru.ru_entries:
            return _tex_image(attribdb_io.read_entry(self.ru.ru, self.ru.ru_entries[n]))
        if n in idx:
            return _tex_image(ta.blob(idx[n][0]))
        return None

    def portrait(self, number):
        return self._get("plsh_%d" % number, self.fe, self.fen)

    def label(self, number):
        """The team-select name label (PLYN_<number>, 256 x 32)."""
        return self._get("plyn_%d" % number, self.fe, self.fen)

    def fe_picture(self, name):
        return self._get(name, self.fe, self.fen)

    def team_pictures(self, number):
        """{kind: picture} - the front end's pictures for team number (AssetID): TMLG logo, TMPN
        LED panel, TMSI select tile, ... (TM<kind>_<number>)."""
        out = {}
        names = set(self.fen) | set(self.ru.ru_entries)
        for n in sorted(names):
            m = re.match(r"(tm[a-z0-9]+)_%d$" % number, n)
            if m:
                img = self.fe_picture(n)
                if img is not None:
                    out[m.group(1)] = img
        return out

    def name_picture(self, name):
        return self._get(name, self.hud, self.hudn)


class BaseGame:
    """The base game's own player pictures (ge_player_big.ast, and dlc_textures/*.dds beside it),
    which a pack names ("game:larry_bird_home_head_dif") instead of carrying a copy."""
    _ta = _idx = None

    @classmethod
    def _load(cls):
        if cls._ta is None:
            import textures
            pe = _pe()
            cls._ta = textures.TexArchive(os.path.join(pe.GAME, PLAYER_TEX))
            cls._idx = tex_index(cls._ta)
        return cls._ta, cls._idx

    _pics = None

    @classmethod
    def pics(cls):
        if cls._pics is None:
            ta, _idx = cls._load()
            cls._pics = Pictures(_pe().GAME, ta)
        return cls._pics

    @classmethod
    def has(cls, name):
        return cls.pics().has(name)

    @classmethod
    def picture(cls, name):
        return cls.pics().picture(name)

    @classmethod
    def same_as_stock(cls, name, blob):
        """Whether a game's texture `name` (its entry, blob) is the base game's, unchanged."""
        ta, idx = cls._load()
        if name.lower() not in idx:
            return False
        stock = ta.blob(idx[name.lower()][0])
        return stock == blob or same_picture(_tex_image(stock), blob)

    _model = _models = _names = _faces = _teams = None

    @classmethod
    def team_row(cls, team_id):
        """The base game's team row for this slot: {field: value}, or None."""
        if cls._teams is None:
            pe = _pe()
            r = pe.Roster(pe.GAME)
            cls._teams = {r.tm.get(x, "ID"): {f: r.tm.get(x, f) for f in r.tm.t.longnames} for x in r.tm.t.rows()}
        return cls._teams.get(team_id)

    @classmethod
    def faces(cls):
        if cls._faces is None:
            cls._faces = Faces(_pe().GAME)
        return cls._faces

    @classmethod
    def look(cls, key):
        """The base game's model `key` as a team pack writes it: (model fields, [uniform pictures])
        - pictures as {slot word: "game:<texture>"} - or None if the game has no such model."""
        if cls._model is None:
            cls._model = ModelFile(_pe().GAME).m
            cls._models = all_models(cls._model)
            cls._model.players.update(cls._models)
        m, models = cls._model, cls._models
        if key not in models:
            return None
        fields = {"body": m.get(key, "Body"), "jersey": m.get(key, "Jersey"), "head": m.get(key, "Head"),
                  "shoes": m.get(key, "Shoes"), "head_scale": float(m.get(key, "HeadScale"))}
        if key + "_r" in models:
            fields["reflection_head_scale"] = float(m.get(key + "_r", "HeadScale"))
        packs = [{w: GAME_REF + m.pack_get(play, sl).lower() for sl, w in SLOTS.items() if m.pack_get(play, sl)}
                 for _pk, play in m.packs(key)]
        return fields, packs

    @classmethod
    def player_named(cls, first, last):
        """The base game's model for a player of this name (its lowest ID), or None."""
        if cls._names is None:
            pe = _pe()
            r = pe.Roster(pe.GAME)
            out = {}
            for row in sorted(r.p.t.rows(), key=lambda x: r.p.get(x, "ID")):
                if r.p.get(row, "Deleted"):
                    continue
                who = (str(r.p.get(row, "FirstName")).strip().lower(), str(r.p.get(row, "LastName")).strip().lower())
                if who[1] and who not in out:
                    out[who] = r.p.get(row, "AttribKey")
            cls._names = out
        return cls._names.get((str(first).strip().lower(), str(last).strip().lower()))


def resolve_player(p):
    """A pack's player with "game_player" filled in from the game's own: its model fields and
    uniform pictures, wherever the pack doesn't give its own (what the pack gives wins)."""
    key = p.get("game_player")
    look = BaseGame.look(key) if key else None
    if not look:
        return p.get("model", {}), p.get("uniforms", []), (key and "no player model %r in the game" % key)
    fields, packs = look
    model = dict(fields)
    model.update(p.get("model", {}))
    own = p.get("uniforms") or [{}] * len(packs)
    unis = []
    for j, u in enumerate(own):
        merged = dict(packs[min(j, len(packs) - 1)]) if packs else {}
        merged.update(u)
        unis.append(merged)
    return model, unis, None


# --------------------------------------------------------------------------------------- export
def looks_like_game(m, key, pics, bkey):
    """Whether model key (in this game/mod) shows exactly the game's own player bkey's face and
    body (its first uniform's pictures)."""
    look = BaseGame.look(bkey)
    packs = m.packs(key)
    if not look or not look[1] or not packs:
        return False
    mine = {w: m.pack_get(packs[0][1], sl) for sl, w in SLOTS.items()}
    for w in ("head", "body"):
        theirs = look[1][0].get(w, "")[len(GAME_REF):]
        if bool(mine.get(w)) != bool(theirs):
            return False
        if theirs and not same_image(pics.picture(mine[w]), BaseGame.picture(theirs)):
            return False
    return True


def export(root, team_id, out, say=print, game_players=False):
    """game_players: a player the base game has (same name) is written as "game_player": its
    model and its face, body and shoes come from each game it goes into; only the uniform
    (jersey) is carried; "same": only where his face and body are exactly the game's own (a mod's
    new face is kept). Otherwise everything is carried (pictures identical to the game's own,
    by name, are still named rather than copied)."""
    import textures
    pe = _pe()
    r = pe.Roster(root)
    trow = next((x for x in r.tm.t.rows() if r.tm.get(x, "ID") == team_id), None)
    if trow is None:
        raise ValueError("no team %d" % team_id)
    m = ModelFile(root).m
    models = all_models(m)
    m.players.update(models)
    pics = Pictures(root)
    faces = Faces(root)
    skeys = stock_keys()
    snames = stock_names()
    pu = r.db.tables["playerunlocks"]
    files = {}            # path in the pack -> bytes
    by_picture = {}       # picture hash -> path (one file per picture)
    notes = []

    def picture_file(texname, path):
        img = pics.picture(texname)
        if img is None:
            notes.append("no picture %s in this game/mod" % texname)
            return None
        # The base game's own picture (a stock shoe, a legend's face): named, not copied.
        if same_image(img, BaseGame.picture(texname)):
            return GAME_REF + texname.lower()
        # Uniforms shared by several players are one file; each player's own pictures are theirs.
        h = hashlib.md5(img.tobytes()).hexdigest() if path.startswith("uniforms/") else path
        if h not in by_picture:
            by_picture[h] = path
            files[path] = png_bytes(img)
        return by_picture[h]

    team = {}
    for f in [f for f in pe.TEAM_FIELDS if f in r.tm.t.longnames] + sorted(
            f for f in r.tm.t.longnames if f not in pe.TEAM_FIELDS):
        if f in SKIP_TEAM:
            continue
        v = r.tm.get(trow, f)
        team[f] = "#%06X" % v if f in COLOURS else v
    players, used_names = [], set()
    for row in r.p.t.rows():
        if r.p.get(row, "Deleted") or r.p.get(row, "TeamId") != team_id:
            continue
        if str(r.p.get(row, "AttribKey")).startswith("stickman") or not (
                "%s%s" % (r.p.get(row, "FirstName"), r.p.get(row, "LastName"))).strip():
            continue      # (blank placeholder players)
        names = [f for f in pe.DETAILS + pe.RATINGS + pe.PACKAGES if f in r.p.t.longnames]
        names += sorted(f for f in r.p.t.longnames if f not in names)
        fields = {f: r.p.get(row, f) for f in names if f not in SKIP_PLAYER}
        name = ("%s %s" % (fields.get("FirstName", ""), fields.get("LastName", ""))).strip()
        folder = slug(name)
        while folder in used_names:
            folder += "_2"
        used_names.add(folder)
        p = {"name": name, "fields": fields}
        number = r.p.get(row, "AssetID")
        img = faces.portrait(number)
        if img is not None:
            p["portrait"] = (GAME_REF + "plsh_%d" % number) if same_image(img, BaseGame.faces().portrait(number)) \
                else "players/%s/portrait.png" % folder
            if not p["portrait"].startswith(GAME_REF):
                files[p["portrait"]] = png_bytes(img)
        # The HUD's name picture for this number: the game's own player's at that number (a mod
        # repaints it). Still the stock picture of a texture named after someone else - another
        # man's name - or none: painted from his last name instead.
        nt = (skeys[number] + "_name_tex") if number in skeys else None
        img = faces.name_picture(nt) if nt else None
        last = str(fields.get("LastName", "")).strip()
        stock = BaseGame.faces().name_picture(nt) if nt else None
        someone_else = slug(last) not in slug(snames.get(number, ""))
        if img is not None and same_image(img, stock) and someone_else:
            img = None
        if img is None and last:
            import namepic
            img = namepic.paint(last)
            nt = None
        if img is not None:
            p["name_picture"] = (GAME_REF + nt) if nt and same_image(img, stock) else "players/%s/name.png" % folder
            if not p["name_picture"].startswith(GAME_REF):
                files[p["name_picture"]] = png_bytes(img)
        img = faces.label(number)
        lstock = BaseGame.faces().label(number)
        if (img is None or (same_image(img, lstock) and someone_else)) and last:
            import namepic
            img = namepic.paint(last, (256, 32))
        if img is not None:
            p["label"] = (GAME_REF + "plyn_%d" % number) if same_image(img, lstock) else "players/%s/label.png" % folder
            if not p["label"].startswith(GAME_REF):
                files[p["label"]] = png_bytes(img)
        if row < pu.count:
            p["unlocked"] = pu.get(row, "Unlocked")
        key = r.p.get(row, "AttribKey")
        bkey = BaseGame.player_named(fields.get("FirstName", ""), fields.get("LastName", "")) \
            if game_players else None
        if bkey and game_players == "same" and key in models and not looks_like_game(m, key, pics, bkey):
            bkey = None
        if bkey and key in models and BaseGame.look(bkey):
            p["game_player"] = bkey
            uniforms = []
            for _pk, play in m.packs(key):
                u = {}
                t = m.pack_get(play, "Jersey")
                if t:
                    got = picture_file(t, "uniforms/%s.png" % t.lower())
                    if got:
                        u["jersey"] = got
                uniforms.append(u)
            p["uniforms"] = uniforms
            notes.append("%s: the game's own %s (only the uniform carried)" % (name, bkey))
        elif key in models:
            p["model"] = {"body": m.get(key, "Body"), "jersey": m.get(key, "Jersey"), "head": m.get(key, "Head"),
                          "shoes": m.get(key, "Shoes"), "head_scale": float(m.get(key, "HeadScale"))}
            if key + "_r" in models:
                p["model"]["reflection_head_scale"] = float(m.get(key + "_r", "HeadScale"))
            uniforms = []
            for _pk, play in m.packs(key):
                u = {}
                for slot, word in SLOTS.items():
                    t = m.pack_get(play, slot)
                    if not t:
                        continue
                    path = ("uniforms/%s.png" % t.lower()) if slot in ("Jersey", "Shoes") else \
                        "players/%s/%s.png" % (folder, word)
                    got = picture_file(t, path)
                    if got:
                        u[word] = got
                uniforms.append(u)
            p["uniforms"] = uniforms
        else:
            p["dlc_model"] = key
            p["dlc_reflection"] = r.p.get(row, "ReflectionKey")
            notes.append("%s: DLC model %s (named: needs the DLC)" % (name, key))
        players.append(p)
    art = {}
    tnum = r.tm.get(trow, "AssetID")
    for kind, img in faces.team_pictures(tnum).items():
        stock = BaseGame.faces().fe_picture("%s_%d" % (kind, tnum))
        if same_image(img, stock):
            art["fe_" + kind] = GAME_REF + "%s_%d" % (kind, tnum)
        else:
            art["fe_" + kind] = "art/fe_%s.png" % kind
            files[art["fe_" + kind]] = png_bytes(img)
    s = art_sets().get(r.tm.get(trow, "RenderAssetID"))
    if s:
        ht = textures.TexArchive(os.path.join(root, HUD_TEX))
        htn = tex_index(ht)
        for word, pattern in ART.items():
            n = pattern.format(S=s).lower()
            if n in htn:
                path = "art/%s.png" % word
                files[path] = png_bytes(textures.to_image(ht.blob(htn[n][0])))
                art[word] = path
    meta = {"format": FORMAT, "team": team, "art": art, "players": players,
            "sounds": {k: [] for k in SOUNDS},
            "about": "Made with nbajam-ofe-tools teampack.py. Edit anything; pictures may be any size. "
                     "Put announcer calls in sounds/ and list them under \"sounds\"."}
    files["team.json"] = json.dumps(meta, indent=2).encode()
    if out.lower().endswith((".jamteam", ".zip")):
        tmp = out + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for path, data in files.items():
                z.writestr(path, data)
        os.replace(tmp, out)
    else:
        for path, data in files.items():
            p = os.path.join(out, *path.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(data)
        os.makedirs(os.path.join(out, "sounds"), exist_ok=True)
    say("Exported %s %s: %d players, %d pictures -> %s" % (team["City"], team["Name"], len(players),
                                                           len(files) - 1, out))
    for n in notes:
        say("  note: " + n)
    return meta


# ------------------------------------------------------------------------------------ new team
def new_team(out, city, name, short, primary, secondary, players, logo=None, say=print):
    """A new team folder: the team (based on the base game's Miami Heat row: arena, division...),
    all its pictures and two jerseys in its colours (teamart.py), and players - each "Name" of a
    player the game has (his look and ratings), or "New Name=Player" (a new player with that
    player's look and ratings, to edit). Returns the problems (names not found)."""
    import teamart
    from PIL import Image
    pe = _pe()
    r = pe.Roster(pe.GAME)
    by_name = {}
    for x in sorted(r.p.t.rows(), key=lambda y: r.p.get(y, "ID")):
        if r.p.get(x, "Deleted"):
            continue
        full = ("%s %s" % (r.p.get(x, "FirstName"), r.p.get(x, "LastName"))).strip().lower()
        by_name.setdefault(" ".join(full.split()), x)
    trow = next(x for x in r.tm.t.rows() if r.tm.get(x, "ID") == 14)
    team = {}
    for f in [f for f in pe.TEAM_FIELDS if f in r.tm.t.longnames]:
        if f in SKIP_TEAM:
            continue
        v = r.tm.get(trow, f)
        team[f] = "#%06X" % v if f in COLOURS else v
    team.update({"City": city, "Name": name, "PrimaryColour": primary.upper(), "SecondaryColour": secondary.upper(),
                 "Unlocked": 1})
    os.makedirs(os.path.join(out, "art"), exist_ok=True)
    os.makedirs(os.path.join(out, "uniforms"), exist_ok=True)
    os.makedirs(os.path.join(out, "players"), exist_ok=True)
    os.makedirs(os.path.join(out, "sounds"), exist_ok=True)
    logo_img = Image.open(logo).convert("RGBA") if logo else None
    art = {}
    for k, img in teamart.make(city, name, short, primary, secondary, logo_img).items():
        img.save(os.path.join(out, "art", k + ".png"))
        art[k] = "art/%s.png" % k
    if logo_img is not None:
        logo_img.save(os.path.join(out, "art", "emblem.png"))
    home, away = teamart.jerseys(primary, secondary, short)
    home.save(os.path.join(out, "uniforms", "home_jersey.png"))
    away.save(os.path.join(out, "uniforms", "away_jersey.png"))
    problems, plist = [], []
    order = [f for f in pe.DETAILS + pe.RATINGS + pe.PACKAGES if f in r.p.t.longnames]
    order += sorted(f for f in r.p.t.longnames if f not in order)
    for k, entry in enumerate(players):
        new_name, _, like = entry.partition("=")
        like = (like or new_name).strip()
        x = by_name.get(" ".join(like.lower().split()))
        if x is None:
            problems.append("no player named %r in the game" % like)
            continue
        fields = {f: r.p.get(x, f) for f in order if f not in SKIP_PLAYER}
        first, _, last = new_name.strip().partition(" ")
        if "=" in entry:
            fields["FirstName"], fields["LastName"] = first, last or first
        fields["RosterPosition"] = k
        key = r.p.get(x, "AttribKey")
        look = BaseGame.look(key)
        n = len(look[1]) if look else 2
        # uniform 0 is the away one in the game's packs, 1 the home one
        unis = [{"jersey": "uniforms/away_jersey.png"}, {"jersey": "uniforms/home_jersey.png"}][:max(1, n)]
        p = {"name": ("%s %s" % (fields.get("FirstName", ""), fields.get("LastName", ""))).strip(),
             "game_player": key, "fields": fields, "uniforms": unis}
        if "=" in entry:      # a new man: his own name pictures (the look's portrait for now)
            import namepic
            folder = os.path.join(out, "players", slug(p["name"]))
            os.makedirs(folder, exist_ok=True)
            namepic.paint(fields["LastName"]).save(os.path.join(folder, "name.png"))
            namepic.paint(fields["LastName"], (256, 32)).save(os.path.join(folder, "label.png"))
            p["name_picture"] = "players/%s/name.png" % slug(p["name"])
            p["label"] = "players/%s/label.png" % slug(p["name"])
            p["portrait"] = GAME_REF + "plsh_%d" % r.p.get(x, "AssetID")
            p["fields"]["AssetID"] = -1          # (a number of his own is found on import)
        plist.append(p)
    meta = {"format": FORMAT, "team": team, "art": art, "players": plist, "sounds": {k: [] for k in SOUNDS},
            "about": "Made with teampack.py new. Edit anything: team.json, the pictures in art/ and "
                     "uniforms/ (any size), add players (a \"game_player\" takes a game player's look; "
                     "give \"uniforms\" pictures or \"model\" values of your own to override)."}
    open(os.path.join(out, "team.json"), "w").write(json.dumps(meta, indent=2))
    say("New team %s %s: %d players, %d pictures -> %s" % (city, name, len(plist), len(art) + 2, out))
    for pr in problems:
        say("  " + pr)
    return problems


# ------------------------------------------------------------------------------------- packs
class Pack:
    """A team folder or a .jamteam (zip)."""

    def __init__(self, path):
        self.path = path
        if os.path.isdir(path):
            self._read = lambda p: open(os.path.join(path, *p.split("/")), "rb").read()
            self.exists = lambda p: os.path.exists(os.path.join(path, *p.split("/")))
        else:
            z = zipfile.ZipFile(path)
            names = {n.lstrip("/") for n in z.namelist()}
            top = ""
            if "team.json" not in names:     # (zipped with its folder)
                tops = [n[:-len("team.json")] for n in names if n.endswith("/team.json")]
                top = tops[0] if tops else ""
            self._read = lambda p: z.read(top + p)
            self.exists = lambda p: (top + p) in names
        self.meta = json.loads(self._read("team.json"))
        if not str(self.meta.get("format", "")).startswith("jamteam/2"):
            raise ValueError("%s: not a team pack" % path)
        self.team = self.meta["team"]
        self.players = self.meta.get("players", [])
        self.title = ("%s %s" % (self.team.get("City", ""), self.team.get("Name", ""))).strip()

    def image(self, p):
        from PIL import Image
        if p.startswith(GAME_REF + "plsh_") or p.startswith(GAME_REF + "plyn_") or \
                re.match(r"tm[a-z0-9]+_\d+$", p[len(GAME_REF):] if p.startswith(GAME_REF) else ""):
            img = BaseGame.faces().fe_picture(p[len(GAME_REF):])
        elif p.endswith("_name_tex") and p.startswith(GAME_REF):
            img = BaseGame.faces().name_picture(p[len(GAME_REF):])
        else:
            img = None
        if img is not None:
            return img
        if p.startswith(GAME_REF):
            img = BaseGame.picture(p[len(GAME_REF):])
            if img is None:
                raise ValueError("this game has no picture %s" % p)
            return img
        return Image.open(io.BytesIO(self._read(p))).convert("RGBA")

    def has(self, p):
        if p.startswith(GAME_REF):
            n = p[len(GAME_REF):]
            if n.startswith(("plsh_", "plyn_")) or re.match(r"tm[a-z0-9]+_\d+$", n):
                return BaseGame.faces().fe_picture(n) is not None
            if n.endswith("_name_tex"):
                return BaseGame.faces().name_picture(n) is not None
            return BaseGame.has(n)
        return self.exists(p)

    def file(self, p):
        return self._read(p)


def find_packs(paths):
    out = []
    for p in paths:
        if os.path.isdir(p) and not os.path.exists(os.path.join(p, "team.json")):
            for n in sorted(os.listdir(p)):
                q = os.path.join(p, n)
                if os.path.exists(os.path.join(q, "team.json")) or n.lower().endswith(".jamteam"):
                    out.append(Pack(q))
        else:
            out.append(Pack(p))
    return out


# ------------------------------------------------------------------------------------ import
class NeedRoom(RuntimeError):
    def __init__(self, title, players, pictures, donors):
        self.title, self.players, self.pictures, self.donors = title, players, pictures, donors
        super().__init__("%s needs room for %d more player(s)%s - players that could make room: %d"
                         % (title, players, " and %d picture(s)" % pictures if pictures else "", len(donors)))


class Game:
    """A game/mod open for importing: everything is changed in memory, then save() writes it."""

    def __init__(self, root, game=None, say=print):
        import textures
        pe = _pe()
        self.pe, self.root, self.say = pe, root, say
        self.game = game or pe.GAME
        self.r = pe.Roster(root)
        self.mf = ModelFile(root)
        self.m = self.mf.m
        self.m._index_collections()
        self.models = all_models(self.m)
        self.m.players.update(self.models)
        self.tpc = {n: pe.u32(self.m.data, lay + 4) for n, lay in self.models.items()}
        self.packs_of = {n: self.m.packs(n) for n in self.models}
        self.pt = textures.TexArchive(os.path.join(root, PLAYER_TEX))
        self.ptn = tex_index(self.pt)
        self.ru_names = set(Pictures(root, self.pt).ru_entries)
        self.ht = textures.TexArchive(os.path.join(root, HUD_TEX))
        self.htn = tex_index(self.ht)
        self.sets = art_sets(self.htn)
        self.fe = textures.TexArchive(os.path.join(root, FE_TEX))
        self.fen = tex_index(self.fe)
        self.skeys = stock_keys()
        self.numbers_taken = set()
        self.report_extra = []
        self.unlock_rows = set()
        self.codes = speech_codes()
        self.sounds = []            # (line category, sound file bytes, name)
        self.changed_teams = set()
        self.report = []

    # -- who is where
    def name(self, row):
        return ("%s %s" % (self.r.p.get(row, "FirstName"), self.r.p.get(row, "LastName"))).strip()

    def live(self):
        return [x for x in self.r.p.t.rows() if not self.r.p.get(x, "Deleted")]

    def team_row(self, tid):
        return next((x for x in self.r.tm.t.rows() if self.r.tm.get(x, "ID") == tid), None)

    def team_label(self, tid):
        x = self.team_row(tid)
        return ("%s %s" % (self.r.tm.get(x, "City"), self.r.tm.get(x, "Name"))).strip()

    def empty_teams(self):
        have = {self.r.p.get(x, "TeamId") for x in self.live()}
        return [self.r.tm.get(x, "ID") for x in self.r.tm.t.rows() if self.r.tm.get(x, "ID") not in have]

    def donors(self, exclude_team=None):
        """Players nobody plays as, in the order they're taken: [(row, kind)]."""
        out, seen = [], set()
        for kind, test in DONORS:
            for x in self.live():
                t = self.r.p.get(x, "TeamId")
                # what a player IS goes by the game's own player at his number (an imported
                # player can sit on an alien's model and still be Larry Bird)
                stock = self.skeys.get(self.r.p.get(x, "AssetID"), "")
                key = self.r.p.get(x, "AttribKey")
                if kind != "hidden player" and not test(stock, t):
                    continue
                if x not in seen and t != exclude_team and test(key, t):
                    out.append((x, kind))
                    seen.add(x)
        return out

    # -- what's free once some players are gone
    def _free(self, gone):
        gone = set(gone)
        used = set()
        for x in self.live():
            if x not in gone:
                used.add(self.r.p.get(x, "AttribKey"))
                used.add(self.r.p.get(x, "ReflectionKey"))
        used_tpc = {self.tpc[n] for n in used if n in self.tpc}
        used_packs = {pk for n in used if n in self.packs_of for pk, _ in self.packs_of[n]}
        used_tex = set()
        for n in used:
            for _pk, play in self.packs_of.get(n, []):
                for slot in self.m.PACK_SLOTS:
                    t = self.m.pack_get(play, slot)
                    if t:
                        used_tex.add(t.lower())

        def ok(n):
            return (n in self.models and not n.endswith("_r") and not n.startswith("#") and n not in used
                    and self.tpc[n] not in used_tpc and not any(pk in used_packs for pk, _ in self.packs_of[n]))

        order = [self.r.p.get(x, "AttribKey") for x in sorted(gone)] + sorted(self.models)
        models, seen = [], set()
        for n in order:
            if n not in seen and ok(n):
                models.append(n)
            seen.add(n)
        tex, seen = [], set()
        for n in models:          # the free models' own pictures first, then any nobody shows
            for _pk, play in self.packs_of[n]:
                for slot in self.m.PACK_SLOTS:
                    t = self.m.pack_get(play, slot).lower()
                    if t and t in self.ptn and t not in used_tex and t not in seen and t not in self.ru_names:
                        tex.append(t)
                        seen.add(t)
        for names in self.m.textures_by_slot.values():
            for t in (n.lower() for n in names):
                if t in self.ptn and t not in used_tex and t not in seen and t not in self.ru_names:
                    tex.append(t)
                    seen.add(t)
        return models, tex

    def _frees(self, gone, x):
        """Whether taking player row x out (as well as gone) frees a player model."""
        key = self.r.p.get(x, "AttribKey")
        return not any(self.r.p.get(y, "AttribKey") == key for y in self.live() if y != x and y not in gone)

    def needs(self, pack):
        """(player rows, spare models, texture slots) the pack needs at most."""
        own = [p for p in pack.players if not p.get("dlc_model")]
        pictures = {u for p in own for uni in resolve_player(p)[1] for u in uni.values()}
        return len(pack.players), len(own), len(pictures)

    def plan(self, pack, team_id, take=None, auto=False):
        """The players that would leave the game to make room for pack in team team_id.
        take: rows the user chose to make room; auto: take donors in order as needed.
        Raises NeedRoom when there isn't room and neither is given."""
        self.auto = auto
        need_p, need_m, need_t = self.needs(pack)
        old = [x for x in self.live() if self.r.p.get(x, "TeamId") == team_id]
        donors = self.donors(team_id)
        extra = list(take or [])
        while True:
            gone = old + extra
            models, tex = self._free(gone)
            short = max(need_p - len(gone) - len(self.r.free_slots()), need_m - len(models), 0)
            tex_short = max(need_t - len(tex), 0)
            if not short and not tex_short:
                return gone
            if take is not None or not auto:
                raise NeedRoom(pack.title, short, tex_short, [d for d in donors if d[0] not in extra])
            nxt = None
            if need_m - len(models) > 0 or tex_short:     # (a donor that frees a model)
                nxt = next((x for x, _k in donors if x not in extra and
                            self._frees(gone, x)), None)
            if nxt is None and need_p - len(gone) - len(self.r.free_slots()) > 0:
                nxt = next((x for x, _k in donors if x not in extra), None)
            if nxt is None:
                raise RuntimeError("%s doesn't fit: even without every hidden player, alien, JAMbot and "
                                   "mascot there's no room for %d players" % (pack.title, need_p))
            extra.append(nxt)

    def put(self, pack, team_id, gone):
        """Write the pack into team team_id (in memory), the players in gone leaving the game."""
        r, m, pe = self.r, self.m, self.pe
        trow = self.team_row(team_id)
        old = [x for x in self.live() if r.p.get(x, "TeamId") == team_id]
        report = ["%s -> team %d (was %s)" % (pack.title, team_id, self.team_label(team_id))]
        for x in gone:
            if x not in old:
                report.append("  made room: %s (%s)" % (self.name(x), r.p.get(x, "AttribKey")))
        models, tex = self._free(gone)
        rows = (list(gone) + r.free_slots())[:len(pack.players)]
        claimed, placed = set(), {}

        def place(path, prefer, slot=None):
            if path in placed:
                return placed[path]
            if not pack.has(path):
                report.append("  missing picture %s" % path)
                placed[path] = None
                return None
            if path.startswith(GAME_REF):
                name = path[len(GAME_REF):].lower()
                if name in self.ptn and name not in self.ru_names and \
                        BaseGame.same_as_stock(name, self.pt.blob(self.ptn[name][0])):
                    placed[path] = name                   # the game's own, unchanged here: shared
                    return name
            img = pack.image(path)
            stem = path[len(GAME_REF):].lower() if path.startswith(GAME_REF) else                 os.path.splitext(os.path.basename(path))[0].lower()
            if stem in self.ptn and same_picture(img, self.pt.blob(self.ptn[stem][0])):
                placed[path] = stem                       # the game has this picture already
                return stem
            same_size = [c for c in tex if self.ptn[c][1:3] == img.size]
            order = ([prefer] if prefer in tex else []) + same_size + tex
            # a face in a ..._HEAD_DIF texture, a body in a ..._BODY_DIF one: OpenJam's live player
            # swap (the F10 character changer) finds players by their faces under those names
            suffix = {"Head": "_head_dif", "Body": "_body_dif"}.get(slot)
            if suffix:
                order = [c for c in order if c.endswith(suffix)] + [c for c in order if not c.endswith(suffix)]
            else:     # a jersey or shoes: not in a face / body texture (the swap would take it for one)
                named = lambda c: c.endswith(("_head_dif", "_body_dif"))
                order = [c for c in order if not named(c)] + [c for c in order if named(c)]
            for c in order:
                if c not in claimed and c in m.texture_hash:
                    claimed.add(c)
                    i, w, h, _f = self.ptn[c]
                    self.pt.pending[i] = to_entry(img, self.pt.blob(i), w, h)
                    placed[path] = c
                    return c
            report.append("  no free texture for %s: left as it was" % path)
            placed[path] = None
            return None

        given = []
        for p in pack.players:
            if p.get("dlc_model"):
                given.append(p["dlc_model"])           # (a DLC model: used as it is)
                continue
            d = next(n for n in models if n not in given)
            given.append(d)
            mod, unis, problem = resolve_player(p)
            if problem:
                report.append("  %s: %s" % (p["name"], problem))
            for f in pe.REF_FIELDS:
                mesh = mod.get(f.lower())
                if mesh and mesh in m.mesh_hash:
                    m.set(d, f, mesh)
                elif mesh:
                    report.append("  %s: no mesh %s in this game" % (p["name"], mesh))
            if "head_scale" in mod:
                m.set(d, "HeadScale", mod["head_scale"])
            if "reflection_head_scale" in mod and d + "_r" in self.models:
                m.set(d + "_r", "HeadScale", mod["reflection_head_scale"])
            dp = self.packs_of[d]
            if len(unis) > len(dp):
                report.append("  %s: %d uniforms, the model has room for %d" % (p["name"], len(unis), len(dp)))
            for j, uni in enumerate(unis[:len(dp)]):
                play = dp[j][1]
                for slot, word in SLOTS.items():
                    if uni.get(word):
                        c = place(uni[word], m.pack_get(play, slot).lower(), slot)
                        if c:
                            m.pack_set(play, slot, c)
        # The database.
        stock = BaseGame.team_row(team_id)
        for f in ("Category", "Division"):
            if stock and f in stock:
                r.tm.set(trow, f, stock[f])
        for f, v in pack.team.items():
            if f in SKIP_TEAM or f not in r.tm.t.longnames:
                continue
            if f in COLOURS and isinstance(v, str):
                v = int(v.lstrip("#"), 16)
            r.tm.set(trow, f, v)
        pu = r.db.tables["playerunlocks"]
        # A player's portrait and name picture go by AssetID - the game's own player with that ID:
        # a player this game has (same name) gets his AssetID; otherwise the pack's stays.
        own_ids = {}
        for x in sorted(r.p.t.rows(), key=lambda y: r.p.get(y, "ID")):
            who = (str(r.p.get(x, "FirstName")).strip().lower(), str(r.p.get(x, "LastName")).strip().lower())
            if who[1] and who not in own_ids and r.p.get(x, "AssetID") == r.p.get(x, "ID"):
                own_ids[who] = r.p.get(x, "AssetID")
        for p, d, row in zip(pack.players, given, rows):
            for f, v in p.get("fields", {}).items():
                if f not in SKIP_PLAYER and f in r.p.t.longnames and not (f == "AssetID" and v == -1):
                    r.p.set(row, f, v)
            who = (str(p.get("fields", {}).get("FirstName", "")).strip().lower(),
                   str(p.get("fields", {}).get("LastName", "")).strip().lower())
            if who in own_ids and p.get("fields", {}).get("AssetID") != -1:
                r.p.set(row, "AssetID", own_ids[who])
            else:
                n = self._own_number(p, pack, gone, rows)
                if n is not None:
                    r.p.set(row, "AssetID", n)
                    report.append("  %s: player number %d (portrait, name picture)" % (p["name"], n))
                elif p.get("fields", {}).get("AssetID", -1) == -1:
                    look = own_ids.get(tuple(str(p.get("game_player", "")).replace("_", " ").split(" ", 1)))                         if p.get("game_player") else None
                    n = look if look is not None else 0
                    r.p.set(row, "AssetID", n)
                    report.append("  %s: no free player number - shows number %d's portrait and name "
                                  "(allow making room to give him his own)" % (p["name"], n))
                elif "AssetID" in p.get("fields", {}):
                    report.append("  %s: no free player number - portrait and name picture are number %s's"
                                  % (p["name"], p["fields"]["AssetID"]))
            r.p.set(row, "Deleted", 0)
            r.p.set(row, "TeamId", team_id)
            r.p.set(row, "AttribKey", d)
            r.p.set(row, "ReflectionKey", p.get("dlc_reflection") or d if p.get("dlc_model") else
                    d + "_r" if d + "_r" in self.models else d)
            # imported players are playable: a locked one (a store legend the look came from)
            # doesn't show - the game fills his place with player 0 (Joe Johnson)
            if "Unlocked" in r.p.t.longnames:
                r.p.set(row, "Unlocked", 1)
            if row < pu.count:
                pu.set(row, "Unlocked", 1)
            self.unlock_rows.add(row)
        for x in gone:
            if x not in rows:
                r.p.set(x, "Deleted", 1)
        # Team art: this team's set unless another team shares it, then a set no team uses.
        if pack.meta.get("art"):
            renders = {r.tm.get(x, "RenderAssetID") for x in r.tm.t.rows() if x != trow}
            mine = r.tm.get(trow, "RenderAssetID")
            render = next((k for k in [mine, team_id] + sorted(self.sets) if k in self.sets and k not in renders), None)
            if render is None:
                report.append("  no free team-art set: art not imported")
            else:
                r.tm.set(trow, "RenderAssetID", render)
                if any(r.tm.get(x, "AssetID") == r.tm.get(trow, "AssetID") for x in r.tm.t.rows() if x != trow):
                    r.tm.set(trow, "AssetID", render)
                for word, path in pack.meta["art"].items():
                    n = ART.get(word, "").format(S=self.sets[render]).lower()
                    if n in self.htn and pack.exists(path):
                        i, w, h, _f = self.htn[n]
                        self.ht.pending[i] = to_entry(pack.image(path), self.ht.blob(i), w, h)
                report.append("  team art: set %d (%s)" % (render, self.sets[render]))
        # The front end's team pictures (logo, LED panel, select tile...) go by the team's AssetID.
        tnum, wrote = r.tm.get(trow, "AssetID"), 0
        for word, path in pack.meta.get("art", {}).items():
            if not word.startswith("fe_") or not pack.has(path):
                continue
            n = "%s_%d" % (word[3:], tnum)
            if n in self.fen and n not in self._ru_all():
                i, w, h, _f = self.fen[n]
                self.fe.pending[i] = to_entry(pack.image(path), self.fe.blob(i), w, h)
                wrote += 1
        if wrote:
            report.append("  front-end team pictures: %d (team number %d)" % (wrote, tnum))
        # Announcer calls: this team's set unless shared, then a special set no team uses.
        snd = {k: v for k, v in pack.meta.get("sounds", {}).items() if v and k in SOUNDS}
        if snd:
            sids = {r.tm.get(x, "SpeechID") for x in r.tm.t.rows() if x != trow}
            mine = r.tm.get(trow, "SpeechID")
            sid = next((k for k in [mine] + sorted(SPECIAL_SPEECH) if k in self.codes and k not in sids), None)
            if sid is None:
                report.append("  no free announcer set: sounds not imported")
            else:
                r.tm.set(trow, "SpeechID", sid)
                for word, paths in snd.items():
                    for path in paths:
                        self.sounds.append(("%s_%s" % (SOUNDS[word], self.codes[sid]), pack.file(path), path))
                report.append("  announcer: set %d (%s), %d recording(s)" % (sid, self.codes[sid],
                                                                         sum(len(v) for v in snd.values())))
        self.changed_teams.add(team_id)
        report += self.report_extra
        self.report_extra = []
        report.append("  %d players: %s" % (len(given), ", ".join(
            "%s (%s)" % (p["name"], d) for p, d in zip(pack.players, given))))
        self.report += report
        for line in report:
            self.say(line)

    def _own_number(self, p, pack, gone, rows):
        """A player number (AssetID) nobody staying in the game shows, whose portrait and name
        picture this import can repaint with the pack's - taken from the players leaving (or
        whose rows are reused). None if the pack has neither picture or no number is free."""
        r = self.r
        if not (p.get("portrait") or p.get("name_picture") or p.get("label")):
            return None
        leaving = set(gone) | set(rows)
        staying = {r.p.get(x, "AssetID") for x in self.live() if x not in leaving}
        ru = self._ru_all()
        # numbers the players leaving show, then any no player in the game shows, then (room
        # allowed) an alien's or JAMbot's - who then leaves the game
        nums = [r.p.get(x, "AssetID") for x in list(gone) + list(rows)]
        nums += sorted(n for n in self.skeys if n not in staying and n not in nums)
        bots = {}
        if getattr(self, "auto", False):
            for x, kind in self.donors():
                if kind in ("Roswell alien", "JAMbot") and x not in leaving:
                    bots.setdefault(r.p.get(x, "AssetID"), []).append(x)
        for n in nums + sorted(bots):
            if n in self.numbers_taken or ("plsh_%d" % n) in ru:
                continue
            if n in staying and n not in bots:
                continue
            if n in bots and any(r.p.get(y, "AssetID") == n for y in self.live()
                                 if y not in leaving and y not in bots[n]):
                continue
            key = self.skeys.get(n)
            nt = (key + "_name_tex") if key else None
            if ("plsh_%d" % n) not in self.fen or (p.get("name_picture") and (
                    not nt or nt not in self.htn or nt in ru)) or (p.get("label") and (
                    ("plyn_%d" % n) not in self.fen or ("plyn_%d" % n) in ru)):
                continue
            self.numbers_taken.add(n)
            for y in bots.get(n, []):
                if n not in [r.p.get(z, "AssetID") for z in list(gone) + list(rows)]:
                    r.p.set(y, "Deleted", 1)
                    self.report_extra.append("  made room (player number %d): %s" % (n, self.name(y)))
            if p.get("portrait") and pack.has(p["portrait"]):
                i, w, h, _f = self.fen["plsh_%d" % n]
                self.fe.pending[i] = to_entry(pack.image(p["portrait"]), self.fe.blob(i), w, h)
            if p.get("name_picture") and pack.has(p["name_picture"]):
                i, w, h, _f = self.htn[nt]
                self.ht.pending[i] = to_entry(pack.image(p["name_picture"]), self.ht.blob(i), w, h)
            lab = "plyn_%d" % n
            if p.get("label") and pack.has(p["label"]) and lab in self.fen and lab not in ru:
                i, w, h, _f = self.fen[lab]
                self.fe.pending[i] = to_entry(pack.image(p["label"]), self.fe.blob(i), w, h)
            return n
        return None

    def _ru_all(self):
        if not hasattr(self, "_ru_names_all"):
            from bgfa import Archive
            ru = os.path.join(self.root, ROSTER_UPDATE)
            self._ru_names_all = {e["name"].lower() for e in Archive(ru).entries} if os.path.exists(ru) else set()
        return self._ru_names_all

    def save(self):
        if self.fe.pending:
            self.fe.save()
        if self.pt.pending:
            self.pt.save()
        if self.ht.pending:
            self.ht.save()
        self.mf.save()
        self.r.save()
        if self.sounds:
            self._save_sounds()
        self._save_progress()
        if os.path.exists(os.path.join(self.root, "player_swap_index.txt")):
            # OpenJam's live player swap goes by this index: rebuilt for the new players
            import swap_index
            swap_index.build(self.root, log=lambda s: None)

    def _save_sounds(self):
        """Adds the recordings to the announcer bank as it is now (other changes - the classic
        calls, say - stay): appended to samples.sbs, the lines pointed at them."""
        import announcer
        d = os.path.join(self.root, announcer.REL)
        sbr_p, sbs_p = os.path.join(d, "samples.sbr"), os.path.join(d, "samples.sbs")
        for p in (sbr_p, sbs_p):
            if not os.path.exists(p + ".original"):
                os.link(p, p + ".original")
        lines = announcer.lines(self.root)
        by_cat = {}
        for cat, data, name in self.sounds:
            by_cat.setdefault(cat, []).append((data, name))
        sbr = bytearray(open(sbr_p, "rb").read())
        shutil.copyfile(sbs_p, sbs_p + ".new")
        with tempfile.TemporaryDirectory() as tmp, open(sbs_p + ".new", "r+b") as f:
            f.seek(0, 2)
            n = 0
            for cat, recs in by_cat.items():
                at = []
                for data, name in recs:
                    src = os.path.join(tmp, "in_%d%s" % (n, os.path.splitext(name)[1] or ".wav"))
                    wav = os.path.join(tmp, "s%d.wav" % n)
                    n += 1
                    open(src, "wb").write(data)
                    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-ac", "1",
                                    "-ar", str(announcer.RATE), "-c:a", "pcm_s16le", wav], check=True)
                    f.write(b"\0" * ((-f.tell()) % 16))
                    at.append(f.tell())
                    f.write(announcer.stream(announcer.pcm(wav)))
                names = sorted(x for x in lines if announcer.category(x) == cat)
                for i, line in enumerate(names):
                    struct.pack_into(">I", sbr, announcer.TABLE + 4 * lines[line], at[i % len(at)])
        open(sbr_p + ".new", "wb").write(sbr)
        os.replace(sbs_p + ".new", sbs_p)
        os.replace(sbr_p + ".new", sbr_p)

    def _save_progress(self):
        import savefile
        norm = lambda q: os.path.normcase(os.path.normpath(q))
        if norm(self.root) == norm(self.game):
            mod_id = "base"
        elif os.path.dirname(norm(self.root)) == norm(os.path.join(self.game, "mods")):
            mod_id = os.path.basename(norm(self.root))
        else:
            return
        meta = os.path.join(self.root, self.pe.DB_REL, "bounce-meta.xml")
        if not os.path.exists(meta):
            meta = os.path.join(self.game, self.pe.DB_REL, "bounce-meta.xml")
        src = self.r.tm.t
        rows = {src.get(x, src.longnames["ID"]): x for x in range(src.count)}
        n = 0
        for path in savefile.find_saves(self.game, mod_id):
            ps = savefile.ProgressSave(path, meta)
            dst = ps.db.tables["team"]
            for x in range(dst.count):
                tid = dst.get(x, dst.longnames["ID"])
                if tid in self.changed_teams and tid in rows:
                    for f in src.longnames:
                        if f in dst.longnames:
                            v = src.get(rows[tid], src.longnames[f])
                            if dst.get(x, dst.longnames[f]) != v:
                                dst.set(x, dst.longnames[f], v)
            if "playerunlocks" in ps.db.tables:   # the saves' own copy of who is unlocked
                su = ps.db.tables["playerunlocks"]
                f = su.longnames.get("Unlocked", "Unlocked")
                for row in self.unlock_rows:
                    if row < su.count and su.get(row, f) != 1:
                        su.set(row, f, 1)
            if ps.dirty():
                ps.save(os.path.join(HERE, "..", "save_backups", mod_id))
                n += 1
        self.say("%d progress save(s) updated" % n)


def import_packs(root, packs, over=None, auto=False, dry_run=False, say=print):
    """Import packs into root: into empty team slots in order (or over team `over`, one pack).
    Returns the Game (saved unless dry_run)."""
    g = Game(root, say=say)
    empty = g.empty_teams()
    for pack in packs:
        if over is not None:
            tid = over
        elif empty:
            tid = empty.pop(0)
        else:
            raise RuntimeError("no empty team slot left for %s: choose a team to replace (--over)" % pack.title)
        g.put(pack, tid, g.plan(pack, tid, auto=auto))
    if not dry_run:
        g.save()
    return g


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["export"]:
        export(a[1], int(a[2]), a[3], game_players="same" if "--game-players-same" in a else "--game-players" in a)
    elif a[:1] == ["import"]:
        over = int(a[a.index("--over") + 1]) if "--over" in a else None
        paths = [x for i, x in enumerate(a[2:], 2) if not x.startswith("--") and a[i - 1] != "--over"]
        import_packs(a[1], find_packs(paths), over=over, auto="--auto-room" in a, dry_run="--dry-run" in a)
    elif a[:1] == ["new"]:
        # new OUT "City" "Name" SHORT "#PRIMARY" "#SECONDARY" "Player, Player, New Name=Player" [LOGO]
        new_team(a[1], a[2], a[3], a[4], a[5], a[6], [x.strip() for x in a[7].split(",") if x.strip()],
                 a[8] if len(a) > 8 else None)
    elif a[:1] == ["room"]:
        g = Game(a[1])
        print("empty team slots:", [(t, g.team_label(t)) for t in g.empty_teams()])
        from collections import Counter
        print("players that could make room:", dict(Counter(k for _x, k in g.donors())))
    else:
        print(__doc__)
