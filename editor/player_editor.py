"""ATTRIBDB player model editor (NBA JAM: On Fire Edition, OpenJam).

    python -I player_editor.py

Pick the game or a mod, pick a player model, change its body, jersey, head,
shoes and head scale, then Save. Saving writes attribdb_big.ast back into that
game/mod folder; the first save keeps the untouched file as
attribdb_big.ast.original. "Restore original" puts that file back.
"""
import glob
import os
import re
import shutil
import struct
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import attribdb_io  # noqa: E402
import tdb  # noqa: E402
import savefile  # noqa: E402
import rules  # noqa: E402
import attrib_edit  # noqa: E402
import fe_tweaks  # noqa: E402
import ant_edit  # noqa: E402
import ant_categories  # noqa: E402
import anim_tab  # noqa: E402
import interesting  # noqa: E402
import attrib_categories  # noqa: E402
from bgfa import Archive  # noqa: E402
from dump import Vault, TYPE  # noqa: E402
from vault import T_COLL  # noqa: E402
from vlthash import hash32  # noqa: E402

import paths  # noqa: E402
GAME = paths.GAME_ROOT
NAMES = paths.ATTRIB_NAMES
REL = os.path.join("data", "xenon", "bigs", "attribdb_big.ast")
PLAYER_CLASS = hash32("ge_gen3player") if False else 0xC8F6E072
MESH_CLASS = 0x9FE8FF84
REF_FIELDS = ["Body", "Jersey", "Head", "Shoes"]
u32 = lambda b, o: struct.unpack_from(">I", b, o)[0]


def targets():
    out = [("Base game", os.path.join(GAME, REL))]
    for d in sorted(glob.glob(os.path.join(GAME, "mods", "*"))):
        p = os.path.join(d, REL)
        if os.path.exists(p):
            out.append(("Mod: " + os.path.basename(d), p))
    return out


class Model:
    """An unpacked ATTRIBDB with in-memory edits to player-model layout fields."""

    def __init__(self, ast_path):
        self.ast_path = ast_path
        self.tmp = tempfile.mkdtemp(prefix="attribdb_")
        a = Archive(ast_path)
        for e in a.entries:
            with open(os.path.join(self.tmp, e["name"]), "wb") as f:
                f.write(attribdb_io.read_entry(a, e))
        self.v = Vault(self.tmp, NAMES)
        self.data = bytearray(self.v.bin)
        self.vdata = bytearray(self.v.vlt)
        cls = self.v.classes()
        self.classes = cls
        self.fields = {self.v.n(f["key"]): f for f in cls[PLAYER_CLASS]["fields"]}
        self.players = {}  # name -> layout offset in BIN
        meshes = []
        for _k, t, _s, off in self.v.exports:
            if t != T_COLL:
                continue
            key, ck = struct.unpack_from(">II", self.v.vlt, off)
            if ck == PLAYER_CLASS:
                lay = self.v.ptr.get(off + 0x1C)
                name = self.v.n(key)
                if lay is not None and not name.endswith("_r"):
                    self.players[name] = lay
            elif ck == MESH_CLASS:
                meshes.append(self.v.n(key))
        meshes.sort()
        self.mesh_hash = {m: (int(m[1:], 16) if m.startswith("#") else hash32(m)) for m in meshes}
        self.choices = {
            "Body": [m for m in meshes if "body" in m and not m.endswith("_r_mesh")],
            "Jersey": [m for m in meshes if "jersey" in m and not m.endswith("_r_mesh")],
            "Head": [m for m in meshes if "head" in m and not m.endswith("_r_mesh")],
            "Shoes": [m for m in meshes if ("shoe" in m or "nike" in m or "adidas" in m or "jordan" in m
                                            or "reebok" in m or "converse" in m) and not m.endswith("_r_mesh")],
        }

    PACK_SLOTS = {"Jersey": 0x0C, "Shoes": 0x00, "Head": 0x24, "Body": 0x30}

    def _index_collections(self):
        if hasattr(self, "coll_off"):
            return
        self.coll_off = {}
        self.textures_by_slot = {k: set() for k in self.PACK_SLOTS}
        tex_class = 0xED5E8A2C
        self.texture_hash = {}
        for _k, t, _s, off in self.v.exports:
            if t != T_COLL:
                continue
            key, ck = struct.unpack_from(">II", self.v.vlt, off)
            self.coll_off[key] = off
            if ck == tex_class:
                self.texture_hash[self.v.n(key)] = key
        for pk in self._all_packs():
            lay = self.v.ptr.get(self.coll_off[pk] + 0x1C)
            for slot, o in self.PACK_SLOTS.items():
                k = u32(self.data, lay + o + 4)
                if k:
                    self.textures_by_slot[slot].add(self.v.n(k))
        self.textures_by_slot = {k: sorted(v) for k, v in self.textures_by_slot.items()}

    def _all_packs(self):
        pack_class = 0xD7FD12B1
        for _k, t, _s, off in self.v.exports:
            if t == T_COLL and u32(self.v.vlt, off + 4) == pack_class and self.v.ptr.get(off + 0x1C) is not None:
                yield u32(self.v.vlt, off)

    def packs(self, player):
        """[(pack key, layout offset)] for the player's uniforms, via its texture pack collection."""
        self._index_collections()
        lay = self.players[player]
        tpc = u32(self.data, lay + 4)  # first layout field: RefSpec to the texture pack collection
        off = self.coll_off.get(tpc)
        if off is None:
            return []
        nent = u32(self.v.vlt, off + 0x14)
        _nt, tl = struct.unpack_from(">HH", self.v.vlt, off + 0x18)
        base = off + 0x20 + tl * 4
        items = hash32("Items")
        for i in range(nent):
            if u32(self.v.vlt, base + i * 12) == items:
                arr = self.v.ptr.get(base + i * 12 + 4)
                if arr is None:
                    return []
                count, _cap, esize, _p = struct.unpack_from(">HHHH", self.v.bin, arr)
                out = []
                for j in range(count):
                    pk = u32(self.v.bin, arr + 8 + j * esize + 4)
                    poff = self.coll_off.get(pk)
                    play = self.v.ptr.get(poff + 0x1C) if poff is not None else None
                    if play is not None:
                        out.append((pk, play))
                return out
        return []

    def pack_get(self, play, slot):
        k = u32(self.data, play + self.PACK_SLOTS[slot] + 4)
        return self.v.n(k) if k else ""

    def pack_set(self, play, slot, texture):
        if texture not in self.texture_hash:
            raise ValueError("unknown texture %r" % texture)
        struct.pack_into(">I", self.data, play + self.PACK_SLOTS[slot] + 4, self.texture_hash[texture])

    def get(self, player, field):
        f = self.fields[field]
        at = self.players[player] + f["offset"]
        t = TYPE.get(f["type"])
        if t == "RefSpec":
            return self.v.n(u32(self.data, at + 4))
        if t == "Float":
            return "%g" % struct.unpack_from(">f", self.data, at)[0]
        if t == "Text":
            return self.v.value(f["type"], self.data, at, 4).strip("'")
        return str(struct.unpack_from(">i", self.data, at)[0])

    def set(self, player, field, value):
        f = self.fields[field]
        at = self.players[player] + f["offset"]
        t = TYPE.get(f["type"])
        if t == "RefSpec":
            if value not in self.mesh_hash:
                raise ValueError("unknown mesh %r" % value)
            struct.pack_into(">I", self.data, at + 4, self.mesh_hash[value])
        elif t == "Float":
            struct.pack_into(">f", self.data, at, float(value))
        else:
            raise ValueError("field %s is read-only here" % field)

    def dirty(self):
        return self.data != self.v.bin or self.vdata != self.v.vlt

    def save(self):
        out_dir = tempfile.mkdtemp(prefix="attribdb_out_")
        with open(os.path.join(out_dir, "ATTRIBDB_VLT"), "wb") as f:
            f.write(self.vdata)
        with open(os.path.join(out_dir, "ATTRIBDB_BIN"), "wb") as f:
            f.write(self.data)
        backup = self.ast_path + ".original"
        if not os.path.exists(backup):
            shutil.copy2(self.ast_path, backup)
        new = self.ast_path + ".new"
        attribdb_io.pack(self.ast_path, out_dir, new)  # verifies by reading back
        os.replace(new, self.ast_path)
        self.v.bin = bytes(self.data)
        self.v.vlt = bytes(self.vdata)


DB_REL = os.path.join("data", "xenon", "database")
RATINGS = ["Rating_Speed", "Rating_3PT_Shooting", "Rating_2PT_Shooting", "Rating_Dunk", "Rating_Pass",
           "Rating_Dribble", "Rating_Steal", "Rating_Block", "Rating_Strength", "Rating_Clutch"]
PACKAGES = ["Dunk_Package", "Shot_Package", "Loco_Package"]
DETAILS = ["FirstName", "LastName", "TeamId", "JerseyNum", "Height", "ScaledHeight", "Weight",
           "Handedness", "BirthYear", "BirthMonth", "BirthDay", "HotSpot_Id", "Archetype",
           "JerseyPackType", "SpeechID", "AssetID", "AttribKey", "ReflectionKey", "Rating_Overall",
           "RosterPosition", "Unlocked", "Online", "Tendency_Perimeter", "Tendency_Fadeaway",
           "Tendency_Steal", "Tendency_Anklebreaker", "Challenge_Base", "Challenge_Aggression",
           "Challenge_Block", "Challenge_Shove", "Challenge_Spin", "Challenge_Defensive_Lag"]
TEAM_FIELDS = ["City", "Name", "Abbreviation", "PrimaryColour", "SecondaryColour", "BenchColour",
               "Overall", "Division", "Category", "Environment", "Unlocked", "SpeechID", "AssetID",
               "RenderAssetID", "CC_MapLocX", "CC_MapLocY"]
HELP = {
    "Height": "inches; also updates ScaledHeight",
    "ScaledHeight": "model size; stock = inches x 0.0117 + 0.1",
    "TeamId": "99 hides the player",
    "Handedness": "l, r (m = JAMbots)",
    "HotSpot_Id": "see the guide's hot spot image",
    "AttribKey": "player model in ATTRIBDB",
    "ReflectionKey": "usually <AttribKey>_r",
    "Rating_Overall": "sort order on team select",
    "Unlocked": "1 = available without the Jam Store",
    "PrimaryColour": "0xRRGGBB",
    "SecondaryColour": "0xRRGGBB",
}


class Table:
    """One bounce.db table with values shown the way the game means them (stored + range minimum)."""

    def __init__(self, db, name, meta_root):
        self.db, self.t = db, db.tables[name]
        self.low, self.high = {}, {}
        self.warning = ""
        for te in meta_root.iter("table"):
            if te.get("name") == name:
                for fe in te.iter("field"):
                    if fe.get("type") == "DBOFIELDTYPE_INTEGER":
                        self.low[fe.get("name")] = int(fe.get("rangelow") or 0)
                        self.high[fe.get("name")] = int(fe.get("rangehigh") or 0)

    def get(self, row, f):
        v = self.t.get(row, f)
        if isinstance(v, float):
            return round(v, 4)
        return v + self.low.get(f, 0) if isinstance(v, int) else v

    def set(self, row, f, v):
        cur = self.t.get(row, f)
        if isinstance(cur, float):
            self.t.set(row, f, float(v))
        elif isinstance(cur, int):
            v = int(str(v), 0)
            lo, hi = self.low.get(f, 0), self.high.get(f, 0)
            bits = self.t.fields[self.t.short_of(f)][2]
            top = lo + (1 << bits) - 1
            if not lo <= v <= top:
                raise ValueError("%s can only hold %d to %d (it has %d bits)" % (f, lo, top, bits))
            self.t.set(row, f, v - lo)
            self.warning = ("%s = %d is outside EA's normal range %d-%d; it may behave oddly in game"
                            % (f, v, lo, hi)) if hi > lo and not lo <= v <= hi else ""
        else:
            self.t.set(row, f, str(v))


class Roster:
    def __init__(self, root):
        import xml.etree.ElementTree as ET
        self.path = os.path.join(root, DB_REL, "bounce.db")
        meta = os.path.join(root, DB_REL, "bounce-meta.xml")
        if not os.path.exists(meta):
            meta = os.path.join(GAME, DB_REL, "bounce-meta.xml")
        self.db = tdb.DB(self.path, meta)
        mroot = ET.parse(meta).getroot()
        self.orig = bytes(self.db.data)
        self.p = Table(self.db, "player", mroot)
        self.tm = Table(self.db, "team", mroot)
        self.teams = {}  # id -> label
        self.team_rows = {}  # label -> row
        for r in self.tm.t.rows():
            tid = self.tm.get(r, "ID")
            label = "%d  %s %s" % (tid, self.tm.get(r, "City"), self.tm.get(r, "Name"))
            self.teams[tid] = label
            self.team_rows[label] = r
        self.teams[99] = "99  (hidden)"
        self.refresh_rows()
        self.packages = {f: sorted({self.p.get(r, f) for r in self.p.t.rows()} - {""}) for f in PACKAGES}

    def refresh_rows(self):
        self.rows = {}
        for r in self.p.t.rows():
            if self.p.get(r, "Deleted"):
                continue
            name = ("%s %s" % (self.p.get(r, "FirstName"), self.p.get(r, "LastName"))).strip()
            team = self.teams.get(self.p.get(r, "TeamId"), "")
            team = team.split("  ", 1)[1].strip() if "  " in team else team
            self.rows["%s  [#%d]  %s" % (name or self.p.get(r, "AttribKey"), self.p.get(r, "ID"), " ".join(team.split()))] = r

    def free_slots(self):
        return [r for r in self.p.t.rows() if self.p.get(r, "Deleted")]

    def duplicate(self, row):
        """Copy a player into an empty (Deleted) slot, keeping that slot's ID. Returns the new row."""
        free = self.free_slots()
        if not free:
            raise ValueError("no empty player slots left")
        new = free[0]
        t = self.p.t
        new_id = self.p.get(new, "ID")
        a = t.recstart + row * t.reclen
        b = t.recstart + new * t.reclen
        self.db.data[b:b + t.reclen] = self.db.data[a:a + t.reclen]
        self.p.set(new, "ID", new_id)
        self.p.set(new, "Deleted", 0)
        self.p.set(new, "LastName", (self.p.get(row, "LastName") + " II")[:13])
        pu = self.db.tables["playerunlocks"]
        if new < pu.count and row < pu.count:
            pu.set(new, "Unlocked", pu.get(row, "Unlocked"))
        self.refresh_rows()
        return new

    def dirty(self):
        return bytes(self.db.data) != self.orig

    def save(self):
        backup = self.path + ".original"
        if not os.path.exists(backup):
            shutil.copy2(self.path, backup)
        new = self.path + ".new"
        self.db.save(new)
        if tdb.DB(new).check():
            raise RuntimeError("CRC check failed on the written file; nothing was replaced")
        os.replace(new, self.path)
        self.orig = bytes(self.db.data)

    def restore(self):
        backup = self.path + ".original"
        if os.path.exists(backup):
            shutil.copy2(backup, self.path)


INT_RE = re.compile(r"-?\d+")


def step_value(var, delta, commit):
    """The +/- buttons: whole numbers only (anything else is left alone)."""
    v = var.get().strip()
    if INT_RE.fullmatch(v):
        var.set(str(int(v) + delta))
        commit()


def plus_minus(parent, var, commit):
    """A small frame with - and + buttons for a whole-number box."""
    f = ttk.Frame(parent)
    ttk.Button(f, text="\u2212", width=2, command=lambda: step_value(var, -1, commit)).pack(side="left")
    ttk.Button(f, text="+", width=2, command=lambda: step_value(var, 1, commit)).pack(side="left")
    return f


class FieldGrid(ttk.Frame):
    """Label + entry rows bound to a getter/setter; commits on Enter or leaving the box."""

    def __init__(self, parent, fields, columns=2, widths=None, choices=None):
        super().__init__(parent)
        self.vars, self.widgets, self.fields, self.steppers = {}, {}, fields, {}
        self.on_change = None
        choices = choices or {}
        per = (len(fields) + columns - 1) // columns
        for i, f in enumerate(fields):
            c, r = divmod(i, per)
            ttk.Label(self, text=f.replace("_", " ")).grid(row=r, column=c * 4, sticky="w", padx=(0 if c == 0 else 14, 4))
            v = tk.StringVar()
            if f in choices:
                w = ttk.Combobox(self, textvariable=v, width=(widths or {}).get(f, 22), state="readonly")
                w.bind("<<ComboboxSelected>>", lambda e, f=f: self.commit(f))
            else:
                box = ttk.Frame(self)
                w = ttk.Entry(box, textvariable=v, width=(widths or {}).get(f, 14))
                w.pack(side="left")
                w.bind("<Return>", lambda e, f=f: self.commit(f))
                w.bind("<FocusOut>", lambda e, f=f: self.commit(f))
                pm = plus_minus(box, v, lambda f=f: self.commit(f))
                self.steppers[f] = pm
            (w if f in choices else box).grid(row=r, column=c * 4 + 1, sticky="w", pady=1)
            if f in HELP:
                tip = ttk.Label(self, text=HELP[f], foreground="#888")
                tip.grid(row=r, column=c * 4 + 2, sticky="w")
            self.vars[f], self.widgets[f] = v, w
        self.loading = False

    def load(self, values):
        self.loading = True
        for f, v in self.vars.items():
            v.set(values.get(f, ""))
            pm = self.steppers.get(f)
            if pm is not None:   # +/- only next to whole numbers
                if INT_RE.fullmatch(str(values.get(f, "")).strip()):
                    pm.pack(side="left", padx=(2, 0))
                else:
                    pm.pack_forget()
        self.loading = False

    def commit(self, f):
        if not self.loading and self.on_change:
            self.on_change(f, self.vars[f].get())


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OpenJam TE Editor - NBA JAM: On Fire Edition")
        # A normal window, centred: most of a small screen, at most 1360 x 860 on a big one (the
        # tabs scroll when there's more than fits).
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1360, max(800, int(sw * 0.75))), min(860, max(480, int(sh * 0.8)))
        self.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, max(0, (sh - h) // 2 - 20)))
        self.minsize(760, 440)
        self.model = self.roster = None
        self.tlist = targets()

        top = ttk.Frame(self, padding=8)
        top.pack(side="top", fill="x")
        ttk.Label(top, text="Game / mod:").pack(side="left")
        self.target = ttk.Combobox(top, state="readonly", width=70, values=[t[0] for t in self.tlist])
        self.target.pack(side="left", padx=6)
        self.target.bind("<<ComboboxSelected>>", lambda e: self.load())
        ttk.Button(top, text="New mod...", command=self.new_mod).pack(side="left")
        ttk.Button(top, text="Textures...", command=self.open_textures).pack(side="right")
        ttk.Button(top, text="Patches...", command=self.open_patches).pack(side="right", padx=6)
        # "Live..." (live_panel.py: head size / animation / Big Head in the running game from
        # outside) is off: the custom build's F10 panel does all of it and more. The code stays;
        # docs/RUNTIME_FINDINGS.md "Finding players from outside the game" says how it works.

        # Packed before the tabs and at the bottom, so it is always visible.
        bottom = ttk.Frame(self, padding=8)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Restore originals", command=self.restore).pack(side="right")
        ttk.Button(bottom, text="Save", command=self.save).pack(side="right", padx=6)
        self.status = ttk.Label(bottom, text="Pick the base game or a mod to start.")
        self.status.pack(side="left")

        self.nb = ttk.Notebook(self)
        self.nb.pack(side="top", fill="both", expand=True, padx=8)
        self.build_players(self.scroll_tab("Players"))
        self.build_teams(self.scroll_tab("Teams"))
        self.build_saves(self.scroll_tab("Save game"))
        self.build_rules(ttk.Frame(self.nb, padding=6))
        self.build_advanced(ttk.Frame(self.nb, padding=6))
        self.build_dunks(ttk.Frame(self.nb, padding=6))
        self.animations = anim_tab.AnimationsTab(self, ttk.Frame(self.nb, padding=6))
        self.build_music(self.scroll_tab("Music"))
        self.build_classic(self.scroll_tab("Classic arcade"))
        self.build_mods(self.scroll_tab("Modifications"))
        self.protocol("WM_DELETE_WINDOW", self.quit_app)

    def scroll_tab(self, title):
        """A notebook page whose contents scroll both ways when the window is too small."""
        outer = ttk.Frame(self.nb)
        self.nb.add(outer, text=title)
        canvas = tk.Canvas(outer, highlightthickness=0)
        vs = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        hs = ttk.Scrollbar(outer, orient="horizontal", command=canvas.xview)
        inner = ttk.Frame(canvas, padding=6)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")

        def fit(_e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            # stretch the page to the window when there is room, so lists can grow
            canvas.itemconfigure(win, width=max(inner.winfo_reqwidth(), canvas.winfo_width()),
                                 height=max(inner.winfo_reqheight(), canvas.winfo_height()))
        inner.bind("<Configure>", fit)
        canvas.bind("<Configure>", fit)
        canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        vs.pack(side="right", fill="y")
        hs.pack(side="bottom", fill="x")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.bind_all("<MouseWheel>", lambda e: self._wheel(e), add="+")
        outer._canvas = canvas
        inner._title = title
        return inner

    def _wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        while w is not None and not isinstance(w, (tk.Listbox, tk.Canvas)):
            w = w.master
        if isinstance(w, tk.Canvas):
            w.yview_scroll(int(-e.delta / 120), "units")

    # ---------------------------------------------------------------- players
    def build_players(self, tab):
        left = ttk.Frame(tab)
        left.pack(side="left", fill="y")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.fill_players())
        ttk.Entry(left, textvariable=self.search).pack(fill="x")
        self.plist = tk.Listbox(left, width=32, exportselection=False)
        self.plist.pack(fill="y", expand=True)
        self.plist.bind("<<ListboxSelect>>", lambda e: self.show())

        right = ttk.Frame(tab, padding=(10, 0))
        right.pack(side="left", fill="both", expand=True)
        self.title_lbl = ttk.Label(right, text="", font=("Segoe UI", 12, "bold"))
        self.title_lbl.pack(anchor="w")
        row1 = ttk.Frame(right)
        row1.pack(fill="x", pady=4)

        mf = ttk.LabelFrame(row1, text="Model (ATTRIBDB)", padding=6)
        mf.pack(side="left", anchor="n")
        self.boxes = {}
        for i, f in enumerate(REF_FIELDS):
            ttk.Label(mf, text=f).grid(row=i, column=0, sticky="w", pady=2)
            cb = ttk.Combobox(mf, state="readonly", width=32)
            cb.grid(row=i, column=1, sticky="w")
            cb.bind("<<ComboboxSelected>>", lambda e, f=f: self.change_model(f))
            self.boxes[f] = cb
        ttk.Label(mf, text="HeadScale").grid(row=4, column=0, sticky="w", pady=2)
        self.scale = tk.StringVar()
        sc = ttk.Spinbox(mf, from_=0.01, to=10.0, increment=0.05, textvariable=self.scale, width=8,
                         command=lambda: self.change_model("HeadScale"))
        sc.grid(row=4, column=1, sticky="w")
        for ev in ("<Return>", "<FocusOut>"):
            sc.bind(ev, lambda e: self.change_model("HeadScale"))
        self.shared = ttk.Label(mf, text="", foreground="#a50", wraplength=280)
        self.shared.grid(row=5, column=0, columnspan=2, sticky="w")

        wf = ttk.LabelFrame(row1, text="What this player wears (texture pictures)", padding=6)
        wf.pack(side="left", anchor="n", padx=(10, 0))
        self.wear = {}
        for c, title in enumerate(("Uniform 1", "Uniform 2")):
            lbl = ttk.Label(wf, text=title, font=("Segoe UI", 9, "bold"))
            lbl.grid(row=0, column=c * 2 + 1, sticky="w")
            self.wear[(c, "title")] = lbl
            for r, slot in enumerate(("Jersey", "Shoes", "Head", "Body"), start=1):
                if c == 0:
                    ttk.Label(wf, text=slot).grid(row=r, column=0, sticky="w")
                cb = ttk.Combobox(wf, width=27)
                cb.grid(row=r, column=c * 2 + 1, sticky="w", pady=1)
                cb.bind("<<ComboboxSelected>>", lambda e, c=c, slot=slot: self.change_wear(c, slot))
                cb.bind("<Return>", lambda e, c=c, slot=slot: self.change_wear(c, slot))
                ttk.Button(wf, text="View", width=5,
                           command=lambda c=c, slot=slot: self.view_texture(c, slot)).grid(row=r, column=c * 2 + 2, padx=(2, 8))
                self.wear[(c, slot)] = cb
        ttk.Label(wf, text="Pick any texture used in that slot by any player, or type a name.",
                  foreground="#888").grid(row=5, column=0, columnspan=5, sticky="w")
        # the pictures themselves (uniform 1): face, jersey, shoes
        self.pic_frame = ttk.Frame(wf)
        self.pic_frame.grid(row=6, column=0, columnspan=5, sticky="w", pady=(6, 0))
        self.pics = {}
        for i, slot in enumerate(("Head", "Jersey", "Shoes")):
            cell = ttk.Frame(self.pic_frame)
            cell.grid(row=0, column=i, padx=(0, 8), sticky="n")
            lbl = ttk.Label(cell)
            lbl.pack()
            ttk.Label(cell, text=slot, foreground="#888").pack()
            self.pics[slot] = lbl

        rf = ttk.LabelFrame(row1, text="Ratings and animations", padding=6)
        rf.pack(side="left", anchor="n", padx=10)
        self.ratings = FieldGrid(rf, RATINGS + PACKAGES, columns=1,
                                 widths={f: 26 for f in PACKAGES} | {f: 6 for f in RATINGS},
                                 choices={f: 1 for f in PACKAGES})
        self.ratings.pack()
        self.ratings.on_change = self.change_player

        df = ttk.LabelFrame(right, text="Details (bounce.db)", padding=6)
        df.pack(fill="x", pady=6)
        self.details = FieldGrid(df, DETAILS, columns=2,
                                 widths={"TeamId": 26, "AttribKey": 26, "ReflectionKey": 26},
                                 choices={"TeamId": 1, "AttribKey": 1, "ReflectionKey": 1})
        self.details.pack(anchor="w")
        self.details.on_change = self.change_player
        bar = ttk.Frame(right)
        bar.pack(anchor="w")
        ttk.Button(bar, text="Duplicate into free slot", command=self.duplicate).pack(side="left")
        ttk.Button(bar, text="Remove from roster (hide)", command=self.hide_player).pack(side="left", padx=6)
        ttk.Button(bar, text="Reset players & teams to stock", command=lambda: self.reset_tab("players")).pack(side="left", padx=6)
        self.slots_lbl = ttk.Label(bar, text="", foreground="#555")
        self.slots_lbl.pack(side="left", padx=6)

    def duplicate(self):
        row, _key = self.sel()
        if row is None:
            return
        try:
            new = self.roster.duplicate(row)
        except ValueError as ex:
            messagebox.showerror("Duplicate", str(ex))
            return
        label = next(l for l, r in self.roster.rows.items() if r == new)
        self.search.set("")
        self.fill_players()
        idx = list(self.plist.get(0, "end")).index(label)
        self.plist.selection_clear(0, "end")
        self.plist.selection_set(idx)
        self.plist.see(idx)
        self.show()
        self.slots_lbl.config(text="%d free slots" % len(self.roster.free_slots()))
        self.status.config(text="Added %s - rename it, pick a team and model, then Save" % label)

    def hide_player(self):
        row, _key = self.sel()
        if row is None:
            return
        self.roster.p.set(row, "TeamId", 99)
        self.show()
        self.status.config(text="Hidden (team 99) - not saved")

    def fill_players(self):
        if not self.roster:
            return
        q = self.search.get().lower()
        self.plist.delete(0, "end")
        for p in sorted(self.roster.rows, key=str.lower):
            if q in p.lower():
                self.plist.insert("end", p)

    def sel(self):
        s = self.plist.curselection()
        if not s:
            return None, None
        row = self.roster.rows[self.plist.get(s[0])]
        return row, self.roster.p.get(row, "AttribKey")

    def show(self):
        row, key = self.sel()
        if row is None:
            return
        r, m = self.roster, self.model
        self.title_lbl.config(text=self.plist.get(self.plist.curselection()[0]))
        users = [l for l, x in r.rows.items() if r.p.get(x, "AttribKey") == key]
        name = ("%s %s" % (r.p.get(row, "FirstName"), r.p.get(row, "LastName"))).strip()
        borrowed = name and key.replace("_", " ").lower() != name.lower()
        note = ("Model slot: %s (borrowed - in the game this player is %s)" % (key, name)) if borrowed else "Model: " + key
        if len(users) > 1:
            note += "; shared with %d other roster entries, so model changes affect them too" % (len(users) - 1)
        self.shared.config(text=note)
        if key in m.players:
            for f, cb in self.boxes.items():
                cb.set(m.get(key, f))
            self.scale.set(m.get(key, "HeadScale"))
        else:
            for cb in self.boxes.values():
                cb.set("")
            self.scale.set("")
            self.shared.config(text="Model %r not found in ATTRIBDB" % key)
        self.show_wear(key)
        vals = {f: r.p.get(row, f) for f in RATINGS + PACKAGES + DETAILS}
        vals["TeamId"] = r.teams.get(vals["TeamId"], str(vals["TeamId"]))
        self.ratings.load(vals)
        self.details.load(vals)

    def show_wear(self, key):
        m = self.model
        packs = m.packs(key) if key in m.players else []
        self.cur_packs = packs
        for c in range(2):
            have = c < len(packs)
            names = {slot: (m.pack_get(packs[c][1], slot) if have else "") for slot in m.PACK_SLOTS}
            kind = "home" if "home" in names["Jersey"] else "away" if "away" in names["Jersey"] else ""
            self.wear[(c, "title")].config(text="Uniform %d %s" % (c + 1, "(%s)" % kind if kind else ""))
            for slot in m.PACK_SLOTS:
                cb = self.wear[(c, slot)]
                cb["values"] = m.textures_by_slot[slot]
                cb.set(names[slot])
                cb.configure(state="normal" if have else "disabled")
        self.show_pictures()

    def change_wear(self, c, slot):
        row, key = self.sel()
        if row is None or c >= len(getattr(self, "cur_packs", [])):
            return
        val = self.wear[(c, slot)].get().strip()
        play = self.cur_packs[c][1]
        if not val or val == self.model.pack_get(play, slot):
            return
        try:
            self.model.pack_set(play, slot, val)
            self.status.config(text="%s uniform %d %s -> %s (not saved)" % (key, c + 1, slot, val))
            self.show_pictures()
        except ValueError as ex:
            messagebox.showerror("Texture", str(ex))
            self.show_wear(key)

    PIC = 120   # picture size in pixels

    def picture(self, name, head=False):
        """A texture from the player archive as a Tk image (cached); the face for heads."""
        cache = self.__dict__.setdefault("_pic_cache", {})
        key = (name.lower(), head)
        if key in cache:
            return cache[key]
        try:
            from PIL import ImageTk
            import textures
            arch = getattr(self, "_pic_arch", None)
            if arch is None or arch[0] != self.game_root():
                from bgfa import Archive
                a = Archive(os.path.join(self.game_root(), "data", "xenon", "bigs", "ge_player_big.ast"))
                arch = self._pic_arch = (self.game_root(), a, {e["name"].lower(): e for e in a.entries})
            e = arch[2].get(name.lower())
            if e is None:
                cache[key] = None
                return None
            im = textures.to_image(arch[1].read(e)).convert("RGBA")
            if head:   # 4 x 2 photos; the smiling front one
                cw, ch = im.width // 4, im.height // 2
                im = im.crop((2 * cw, 0, 3 * cw, ch))
            im.thumbnail((self.PIC, self.PIC))
            cache[key] = ImageTk.PhotoImage(im)
        except Exception:
            cache[key] = None
        return cache[key]

    def show_pictures(self):
        packs = getattr(self, "cur_packs", [])
        for slot, lbl in self.pics.items():
            name = self.wear[(0, slot)].get().strip() if packs else ""
            img = self.picture(name, head=(slot == "Head")) if name else None
            lbl.configure(image=img or "", text="" if img else "(none)")
            lbl.image = img

    def view_texture(self, c, slot):
        name = self.wear[(c, slot)].get().strip()
        if not name:
            return
        try:
            import texture_browser
        except ImportError as ex:
            messagebox.showerror("Textures", "The texture browser needs Pillow (run with the .venv Python).\n%s" % ex)
            return
        texture_browser.Browser(self, self.game_root(), archive="xenon\\bigs\\ge_player_big.ast", select=name)

    def change_model(self, field):
        row, key = self.sel()
        if row is None or key not in self.model.players:
            return
        try:
            val = self.scale.get() if field == "HeadScale" else self.boxes[field].get()
            if self.model.get(key, field) != val:
                self.model.set(key, field, val)
                self.status.config(text="%s.%s -> %s (not saved)" % (key, field, val))
        except ValueError as ex:
            messagebox.showerror("Invalid value", str(ex))
            self.show()

    def change_player(self, field, val):
        row, _key = self.sel()
        if row is None:
            return
        p = self.roster.p
        try:
            if field == "TeamId":
                val = val.split()[0]
            if str(p.get(row, field)) == str(val):
                return
            p.set(row, field, val)
            warn = p.warning
            if field == "Height":
                p.set(row, "ScaledHeight", round(int(val) * 0.0117 + 0.1, 4))
            self.status.config(text="%s -> %s (not saved)%s" % (field, val, ("   WARNING: " + warn) if warn else ""))
            if field in ("TeamId", "FirstName", "LastName"):   # the list's label for this player changes
                self.roster.refresh_rows()
                self.fill_players()
                self.select_row(row)
        except ValueError as ex:
            messagebox.showerror("Invalid value", str(ex))
        self.show()

    def select_row(self, row):
        for i in range(self.plist.size()):
            if self.roster.rows.get(self.plist.get(i)) == row:
                self.plist.selection_clear(0, "end")
                self.plist.selection_set(i)
                self.plist.see(i)
                return

    # ------------------------------------------------------------------ teams
    def build_saves(self, tab):
        self.progress = None
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Progress save:").pack(side="left")
        self.save_pick = ttk.Combobox(top, state="readonly", width=90)
        self.save_pick.pack(side="left", padx=6)
        self.save_pick.bind("<<ComboboxSelected>>", lambda e: self.load_progress())
        ttk.Label(tab, text="Close the game before saving here, or it will overwrite these changes. "
                  "Every save is backed up first.", foreground="#a50").pack(anchor="w", pady=4)
        acts = ttk.Frame(tab)
        acts.pack(anchor="w", pady=4)
        ttk.Button(acts, text="Unlock all players", command=lambda: self.progress_action("players")).pack(side="left")
        ttk.Button(acts, text="Unlock all teams", command=lambda: self.progress_action("teams")).pack(side="left", padx=6)
        ttk.Button(acts, text="Unlock all Jam Store items",
                   command=lambda: self.progress_action("store")).pack(side="left", padx=6)
        ttk.Button(acts, text="Unlock + own all Jam Store items",
                   command=lambda: self.progress_action("buy")).pack(side="left")
        ttk.Button(acts, text="Complete all challenges (unlocks privileges + boss battles)",
                   command=lambda: self.progress_action("challenges")).pack(side="left", padx=6)
        ttk.Button(acts, text="Save progress", command=self.save_progress).pack(side="left", padx=18)
        self.save_info = ttk.Label(tab, text="", foreground="#555")
        self.save_info.pack(anchor="w")
        pf = ttk.LabelFrame(tab, text="Profile", padding=6)
        pf.pack(fill="both", expand=True, pady=6)
        self.prof_fields = ["Credits", "Exp", "ExpLevel", "Name", "Title", "Icon", "Background", "Wins", "Losses",
                            "WinsVsAI", "GamesPlayed", "MatchesPlayed", "WinStreak", "BestWin", "Points",
                            "DunksMade", "3PtsMade", "2PtsMade", "BlocksMade", "StealsMade", "ShovesMade",
                            "AlleyoopsMade", "OnFire", "TeamFire", "BbSmashed", "CreditsEarned", "CreditsSpent",
                            "JamSessions", "PlayedTime", "CareerTime"]
        self.prof = FieldGrid(pf, self.prof_fields, columns=3)
        self.prof.pack(anchor="w")
        self.prof.on_change = self.change_profile

    def mod_id(self):
        path = self.model.ast_path
        mods = os.path.join(GAME, "mods") + os.sep
        return path[len(mods):].split(os.sep)[0] if path.startswith(mods) else "base"

    def fill_saves(self):
        self.saves = savefile.find_saves(GAME, self.mod_id())
        self.save_pick["values"] = [os.path.relpath(p, os.path.join(GAME, "saves")) for p in self.saves]
        self.progress = None
        self.prof.load({})
        if self.saves:
            self.save_pick.current(len(self.saves) - 1)
            self.load_progress()
        else:
            self.save_pick.set("")
            self.save_info.config(text="No progress save for this game/mod yet - play it once first.")

    def load_progress(self):
        path = self.saves[self.save_pick.current()]
        try:
            self.progress = savefile.ProgressSave(path, os.path.join(GAME, DB_REL, "bounce-meta.xml"))
        except Exception as ex:
            self.progress = None
            self.save_info.config(text="Cannot open: %s" % ex)
            return
        self.show_progress()

    def show_progress(self):
        db = self.progress.db
        up, pu, si = db.tables["userprofile"], db.tables["playerunlocks"], db.tables["storeitems"]
        self.prof.load({f: up.get(0, f) for f in self.prof_fields})
        locked = sum(1 for r in pu.rows() if not pu.get(r, "Unlocked"))
        owned = sum(1 for r in si.rows() if si.get(r, "Purchased"))
        tt = db.tables["team"]
        tlocked = sum(1 for r in tt.rows() if not tt.get(r, "Unlocked"))
        ach = db.tables["achievement"]
        done = sum(1 for r in ach.rows() if ach.get(r, "Achieved"))
        self.save_info.config(text="Locked teams: %d of %d    Locked players: %d of %d    Jam Store items owned: %d of %d    Challenges done: %d of %d%s" % (
            tlocked, tt.count, locked, pu.count, owned, si.count, done, ach.count, "    (unsaved changes)" if self.progress.dirty() else ""))

    def change_profile(self, field, val):
        if not self.progress:
            return
        up = self.progress.db.tables["userprofile"]
        try:
            if str(up.get(0, field)) != str(val):
                up.set(0, field, val if field == "Name" else int(val))
        except ValueError as ex:
            messagebox.showerror("Invalid value", str(ex))
        self.show_progress()

    def progress_action(self, what):
        if not self.progress:
            return
        if what == "players":
            msg = "%d players unlocked" % self.progress.unlock_all_players()
        elif what == "teams":
            msg = "%d teams unlocked (cut 'INVALID' teams left locked)" % self.progress.unlock_all_teams()
        elif what == "challenges":
            msg = "%d challenges marked complete" % self.progress.complete_challenges()
        else:
            msg = "%d store items changed" % self.progress.unlock_store(purchase=(what == "buy"))
        self.show_progress()
        self.status.config(text=msg + " (not saved - press Save progress)")

    def save_progress(self):
        if not self.progress or not self.progress.dirty():
            self.status.config(text="No save changes.")
            return
        if not messagebox.askyesno("Save progress", "Is the game closed? It overwrites the save while running."):
            return
        try:
            self.progress.save(os.path.join(HERE, "..", "save_backups", self.mod_id()))
        except Exception as ex:
            messagebox.showerror("Save failed", str(ex))
            return
        self.show_progress()
        self.status.config(text="Progress saved (a backup is in save_backups).")

    ALL_MODES = "All modes (change everywhere)"
    INTRO = os.path.join("data", "common", "fmv")

    def build_rules(self, tab):
        self.nb.add(tab, text="Rules")
        self.ruleset = None
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Mode:").pack(side="left")
        self.mode_pick = ttk.Combobox(top, state="readonly", width=60)
        self.mode_pick.pack(side="left", padx=6)
        self.mode_pick.bind("<<ComboboxSelected>>", lambda e: self.show_rules())
        ttk.Button(top, text="Reset rules to stock", command=lambda: self.reset_tab("rules")).pack(side="right")
        ttk.Label(tab, text="Default = what a match uses unless you change it in the game menu.  "
                  "Options = choices the menu offers: a list like 2,3,5 or min-max:step like 0-10:1.  "
                  "In game menu = the setting shows in the game's own settings screen and can be changed there; "
                  "unticked, the game always uses the Default. Settings EA hid may show odd labels if you put them in the menu.",
                  foreground="#888", wraplength=1100, justify="left").pack(anchor="w", pady=4)
        holder = ttk.Frame(tab)
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        self.rules_frame = ttk.Frame(canvas)
        self.rules_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.rules_frame, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def game_root(self):
        return self.model.ast_path[: -len(REL)]

    def fill_rules(self):
        self.ruleset = rules.Rules(self.game_root())
        self.mode_files = self.ruleset.modes()
        labels = [self.ALL_MODES] + ["%s  (%s)" % (self.ruleset.names.get(f, f[:-4]), f) for f in self.mode_files]
        self.mode_pick["values"] = labels
        self.mode_pick.current(0)
        self.show_rules()

    def show_rules(self):
        for w in self.rules_frame.winfo_children():
            w.destroy()
        rs = self.ruleset
        sel = self.mode_pick.current()
        fname = None if sel <= 0 else self.mode_files[sel - 1]
        if fname is None:
            data = {t: {"default": d, "range": r, "_shown": sh == n, "_info": "%d modes, shown in %d" % (n, sh)}
                    for t, (d, r, n, sh) in rs.summary().items()}
        else:
            data = {t: dict(a, _shown=(a.get("visible") == "true" and a.get("editable") == "true"), _info="")
                    for t, a in rs.settings(fname).items()}
        for c, h in enumerate(["Setting", "Default", "Options", "In game menu", ""]):
            ttk.Label(self.rules_frame, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=c, sticky="w", padx=4)
        order = list(rules.LABELS) + sorted(t for t in data if t not in rules.LABELS)
        r = 1
        for t in order:
            if t not in data:
                continue
            a = data[t]
            ttk.Label(self.rules_frame, text=rules.LABELS.get(t, t)).grid(row=r, column=0, sticky="w", padx=4)
            for c, attr, w in ((1, "default", 8), (2, "range", 26)):
                v = tk.StringVar(value=a.get(attr, ""))
                cell = ttk.Frame(self.rules_frame)
                cell.grid(row=r, column=c, sticky="w", padx=4, pady=1)
                e = ttk.Entry(cell, textvariable=v, width=w)
                e.pack(side="left")
                commit = (lambda t=t, attr=attr, v=v, f=fname: self.change_rule(f, t, attr, v.get()))
                for ev in ("<Return>", "<FocusOut>"):
                    e.bind(ev, lambda _e, commit=commit: commit())
                if attr == "default" and INT_RE.fullmatch(str(a.get(attr, "")).strip()):
                    plus_minus(cell, v, commit).pack(side="left", padx=(2, 0))
            bv = tk.BooleanVar(value=a["_shown"])
            ttk.Checkbutton(self.rules_frame, variable=bv,
                            command=lambda t=t, bv=bv, f=fname: self.rule_menu(f, t, bv.get())).grid(row=r, column=3)
            ttk.Label(self.rules_frame, text=a["_info"], foreground="#888").grid(row=r, column=4, sticky="w")
            r += 1

    def change_rule(self, fname, setting, attr, value):
        rs = self.ruleset
        value = value.strip()
        if not value:
            return
        try:
            n = rs.set_all(setting, attr, value) if fname is None else int(rs.set(fname, setting, attr, value))
        except ValueError as ex:
            messagebox.showerror("Not allowed", "%s\n\nThe game ignores a default that isn't one of the "
                                 "setting's choices (a quarter length it doesn't offer means no clock). "
                                 "Change the choices (Options) first, or pick one of them." % ex)
            self.show_rules()
            return
        skipped = getattr(rs, "skipped", []) if fname is None else []
        msg = "%s %s -> %s in %d mode file(s) (not saved)" % (setting, attr, value, n)
        if skipped:
            msg += "; left %d mode(s) alone that don't offer %s" % (len(skipped), value)
        self.status.config(text=msg)

    def rule_menu(self, fname, setting, on):
        rs = self.ruleset
        files = rs.modes() if fname is None else [fname]
        n = sum(rs.show_in_menu(f, setting, on) for f in files if setting in rs.settings(f))
        self.status.config(text="%s %s the game menu in %d mode file(s) (not saved)" % (
            setting, "added to" if on else "removed from", n))

    def toggle_boot(self):
        try:
            fe_tweaks.set_skip_boot_screens(self.game_root(), self.boot_var.get())
            self.status.config(text=("Start-up goes straight to Press Start." if self.boot_var.get()
                                     else "Legal / logo / ESRB screens restored.") + " (applied now)")
        except Exception as ex:
            messagebox.showerror("Skip screens", str(ex))
            self.boot_var.set(not self.boot_var.get())

    def toggle_postgame(self):
        try:
            fe_tweaks.set_numbers(self.game_root(), fe_tweaks.FAST_POSTGAME, self.postgame_var.get())
            self.status.config(text=("Match rewards count up faster, highlights are 5 s, the end-of-game "
                                     "menu responds at once." if self.postgame_var.get()
                                     else "Post-game screens back to stock timing.") + " (applied now)")
        except Exception as ex:
            messagebox.showerror("Post-game screens", str(ex))
            self.postgame_var.set(not self.postgame_var.get())

    def toggle_menus(self):
        try:
            fe_tweaks.set_numbers(self.game_root(), fe_tweaks.FAST_MENUS, self.menus_var.get())
            self.status.config(text=("Menu screens slide in/out and menus fade in about 2.5x faster."
                                     if self.menus_var.get()
                                     else "Menu timing back to stock.") + " (applied now)")
        except Exception as ex:
            messagebox.showerror("Faster menus", str(ex))
            self.menus_var.set(not self.menus_var.get())

    def toggle_anykey(self):
        try:
            fe_tweaks.set_any_button_starts(self.game_root(), self.anykey_var.get())
            self.status.config(text=("Any button now gets past Press Start." if self.anykey_var.get()
                                     else "Press Start needs START again.") + " (applied now)")
        except Exception as ex:
            messagebox.showerror("Press Start", str(ex))
            self.anykey_var.set(not self.anykey_var.get())

    def toggle_intro(self):
        fmv = os.path.join(self.game_root(), self.INTRO)
        if self.intro_var.get():
            for p in glob.glob(os.path.join(fmv, "EASbrand*.vp6")):
                os.replace(p, p + ".disabled")
            self.status.config(text="Intro video disabled (files renamed to .disabled). If the game hangs at start, untick this.")
        else:
            for p in glob.glob(os.path.join(fmv, "EASbrand*.vp6.disabled")):
                os.replace(p, p[: -len(".disabled")])
            self.status.config(text="Intro video restored.")

    # ------------------------------------------------------------------ music
    # The soundtrack is the eatrax table: playlist 0 = title screen, 1 = menus, 2 = in game; a
    # song plays when its InPlayList is 1. The progress save keeps its own copy of the table and
    # the game uses that one, so Save writes both (the save after a backup).
    PLAYLISTS = {0: "Title screen", 1: "Menus", 2: "In game"}

    @staticmethod
    def pretty(txt):
        t = str(txt)
        if t.startswith("TXT_"):
            t = t[4:]
        return " ".join(w.capitalize() for w in t.split("_"))

    def build_music(self, tab):
        ttk.Label(tab, text="Music", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(tab, text="Tick the songs to play. Save writes them to the game and to your progress saves "
                  "(each save is backed up first; have the game closed).", foreground="#888").pack(anchor="w", pady=(0, 6))
        # Title song: any audio file as the title screen's music, natively (intro_song.py).
        tf = ttk.LabelFrame(tab, text="Title song", padding=6)
        tf.pack(anchor="w", fill="x", pady=(0, 6))
        ttk.Label(tf, text="Play your own track on the title screen of the game or mod open here (MP3, WAV, "
                  "FLAC...). It loops the whole track. Have the game closed; takes a few seconds.",
                  foreground="#888").pack(anchor="w")
        bar = ttk.Frame(tf)
        bar.pack(anchor="w", pady=(4, 0))
        ttk.Button(bar, text="Use my own track...", command=self.pick_title_song).pack(side="left")
        ttk.Button(bar, text="Game's own", command=self.restore_title_song).pack(side="left", padx=6)
        self.title_song_note = ttk.Label(bar, text="", foreground="#888")
        self.title_song_note.pack(side="left", padx=6)
        self.music_frame = ttk.Frame(tab)
        self.music_frame.pack(anchor="w", fill="x")
        self.music_vars = {}

    # ---- Classic arcade: heads and announcer from the player's own MAME romsets (classic.py)
    def build_classic(self, tab):
        ttk.Label(tab, text="Classic arcade", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(tab, text="The 1993 arcade game's pixel heads and Tournament Edition's announcer, made from your "
                  "own MAME romsets - nothing of the arcade game comes with the editor. They go into the game or "
                  "mod open here. Have the game closed.", foreground="#888", wraplength=640,
                  justify="left").pack(anchor="w", pady=(0, 8))
        hf = ttk.LabelFrame(tab, text="Classic heads (31 legends: Ewing, Pippen, Drexler, Robinson, Malone...)",
                            padding=6)
        hf.pack(anchor="w", fill="x", pady=(0, 8))
        ttk.Label(hf, text="Needs nbajam.zip (NBA Jam, 1993) or a classic_heads.zip. Each legend's face becomes his arcade head, pixel-sharp, "
                  "on his body. Game's faces puts the HD faces back.", foreground="#888", wraplength=620,
                  justify="left").pack(anchor="w")
        bar = ttk.Frame(hf)
        bar.pack(anchor="w", pady=(4, 0))
        ttk.Button(bar, text="Add classic heads...", command=self.classic_heads).pack(side="left")
        ttk.Button(bar, text="Game's faces", command=self.classic_heads_off).pack(side="left", padx=6)
        self.classic_heads_note = ttk.Label(bar, text="", foreground="#888")
        self.classic_heads_note.pack(side="left", padx=6)
        af = ttk.LabelFrame(tab, text="Classic announcer (\"He's on fire!\", \"Boomshakalaka!\", \"From downtown!\")",
                            padding=6)
        af.pack(anchor="w", fill="x")
        ttk.Label(af, text="Needs nbajamte.zip (NBA Jam Tournament Edition) or a classic_announcer.zip. The arcade calls replace On Fire "
                  "Edition's lines for the same moments; the game's own recordings are kept, and the F10 panel's "
                  "Sound page switches between Classic and Original.", foreground="#888", wraplength=620,
                  justify="left").pack(anchor="w")
        bar = ttk.Frame(af)
        bar.pack(anchor="w", pady=(4, 0))
        ttk.Button(bar, text="Add classic announcer...", command=self.classic_announcer).pack(side="left")
        self.classic_ann_note = ttk.Label(bar, text="", foreground="#888")
        self.classic_ann_note.pack(side="left", padx=6)

    def fill_classic(self):
        import classic
        root = self.game_root()
        n = classic.heads_installed(root)
        self.classic_heads_note.config(text="%d classic heads in this game/mod" % n if n else "Not added here")
        self.classic_ann_note.config(text="Added here" if classic.announcer_installed(root) else "Not added here")

    def _romset(self, title, name):
        from tkinter import filedialog
        return filedialog.askopenfilename(title="%s - pick your %s or a classic pack" % (title, name),
                                          filetypes=[("MAME romset or classic pack", "*.zip"), ("All files", "*.*")])

    def _classic_job(self, work, title):
        if not self.model:
            messagebox.showinfo(title, "Pick the base game or a mod first.")
            return

        def done(text):
            self.fill_classic()
            self.status.config(text=text)
            messagebox.showinfo(title, text + "\n\nIt shows from the game's next start.")

        def run(say):
            try:
                return work(say)
            except ValueError as ex:
                raise RuntimeError(str(ex))
        self._job(run, done, title + "...")

    def classic_heads(self):
        import classic
        path = self._romset("Classic heads", "nbajam.zip")
        if path:
            root = self.game_root()
            self._classic_job(lambda say: "%d classic heads added." % classic.install_heads(root, path, say=say),
                              "Classic heads")

    def classic_heads_off(self):
        import classic
        root = self.game_root() if self.model else None
        if root:
            self._classic_job(lambda say: "%d classic heads removed: the game's faces are back."
                              % classic.remove_heads(root, say=say), "Game's faces")

    def classic_announcer(self):
        import classic
        path = self._romset("Classic announcer", "nbajamte.zip")
        if path:
            root = self.game_root()
            self._classic_job(lambda say: "Classic announcer added (%d lines)." % classic.install_announcer(
                root, path, say=say), "Classic announcer")

    def _title_song_job(self, work, done_text, saves_on=True):
        import threading
        import intro_song
        root, mod = self.game_root(), self.mod_id()
        meta = self.db_meta()

        def run():
            try:
                work(intro_song, root)
                if saves_on:   # (the saves keep their own copy of the soundtrack table)
                    intro_song.set_title_in_saves(GAME, mod, meta, on=True)
                self.after(0, lambda: (self.title_song_note.config(text=done_text), self.status.config(text=done_text),
                                       self.fill_music()))
            except Exception as ex:
                self.after(0, lambda ex=ex: messagebox.showerror("Title song", str(ex)))
        self.title_song_note.config(text="Working...")
        threading.Thread(target=run, daemon=True).start()

    def pick_title_song(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(title="Title song", filetypes=[
            ("Audio", "*.mp3 *.wav *.flac *.ogg *.m4a *.aac *.wma"), ("All files", "*.*")])
        if path:
            name = os.path.basename(path)
            self._title_song_job(lambda m, root: m.set_intro(root, path, say=lambda s: None),
                                 "Title song: %s (from the next launch)" % name)

    def restore_title_song(self):
        self._title_song_job(lambda m, root: m.restore(root, say=lambda s: None),
                             "Title song: the game's own again (from the next launch)", saves_on=False)

    def db_meta(self):
        meta = os.path.join(self.game_root(), DB_REL, "bounce-meta.xml")
        return meta if os.path.exists(meta) else os.path.join(GAME, DB_REL, "bounce-meta.xml")

    def eatrax(self, db):
        import xml.etree.ElementTree as ET
        return Table(db, "eatrax", ET.parse(self.db_meta()).getroot())

    def fill_music(self):
        for w in self.music_frame.winfo_children():
            w.destroy()
        self.music_vars = {}
        try:
            t = self.eatrax(self.roster.db)
        except Exception as ex:
            ttk.Label(self.music_frame, text="No soundtrack table: %s" % ex).pack(anchor="w")
            return
        # what the save says wins (the game reads that), else the game's own default
        saved = {}
        try:
            import savefile
            paths = savefile.find_saves(self.game_root(), self.mod_id())
            if paths:
                ps = savefile.ProgressSave(paths[0], self.db_meta())
                st = self.eatrax(ps.db)
                saved = {st.get(r, "ID"): st.get(r, "InPlayList") for r in st.t.rows()}
        except Exception:
            saved = {}
        rows = sorted(t.t.rows(), key=lambda r: (t.get(r, "PlayList"), t.get(r, "TrackNumber")))
        for pl, title in self.PLAYLISTS.items():
            songs = [r for r in rows if t.get(r, "PlayList") == pl]
            if not songs:
                continue
            lf = ttk.LabelFrame(self.music_frame, text="%s (%d)" % (title, len(songs)), padding=6)
            lf.pack(anchor="w", fill="x", pady=4)
            bar = ttk.Frame(lf)
            bar.pack(anchor="w")
            ttk.Button(bar, text="All on", command=lambda pl=pl: self.music_all(pl, 1)).pack(side="left")
            ttk.Button(bar, text="All off", command=lambda pl=pl: self.music_all(pl, 0)).pack(side="left", padx=6)
            for r in songs:
                sid = t.get(r, "ID")
                on = saved.get(sid, t.get(r, "InPlayList"))
                v = tk.BooleanVar(value=bool(on))
                ttk.Checkbutton(lf, variable=v, text="%s  -  %s" % (self.pretty(t.get(r, "ArtistName")), self.pretty(t.get(r, "TrackName"))),
                                command=lambda r=r, v=v: self.music_set(r, v.get())).pack(anchor="w")
                self.music_vars[r] = (v, pl)
        self.music_table = t

    def music_set(self, row, on):
        self.music_dirty = True
        self.status.config(text="Music changed (not saved)")

    def music_all(self, pl, on):
        for r, (v, p) in self.music_vars.items():
            if p == pl:
                v.set(bool(on))
        self.music_dirty = True
        self.status.config(text="%s: all %s (not saved)" % (self.PLAYLISTS[pl], "on" if on else "off"))

    def save_music_to_saves(self):
        """The progress saves get the same choice (the game reads theirs). Returns how many."""
        import savefile
        n = 0
        want = {self.music_table.get(r, "ID"): int(v.get()) for r, (v, _pl) in self.music_vars.items()}
        for path in savefile.find_saves(self.game_root(), self.mod_id()):
            ps = savefile.ProgressSave(path, self.db_meta())
            st = self.eatrax(ps.db)
            for r in st.t.rows():
                sid = st.get(r, "ID")
                if sid in want and st.get(r, "InPlayList") != want[sid]:
                    st.set(r, "InPlayList", want[sid])
            if ps.dirty():
                ps.save(os.path.join(HERE, "..", "save_backups", self.mod_id()))
                n += 1
        return n

    def save_teams_to_saves(self):
        """The progress saves keep their own copy of the team table (the game reads theirs): the
        teams changed here are copied into them, every field. Returns how many saves changed."""
        import savefile
        src = self.roster.tm.t
        rows = {src.get(r, src.longnames["ID"]): r for r in range(src.count)}
        n = 0
        for path in savefile.find_saves(self.game_root(), self.mod_id()):
            ps = savefile.ProgressSave(path, self.db_meta())
            dst = ps.db.tables["team"]
            for r in range(dst.count):
                tid = dst.get(r, dst.longnames["ID"])
                if tid in self.teams_changed and tid in rows:
                    for f in src.longnames:
                        if f in dst.longnames:
                            v = src.get(rows[tid], src.longnames[f])
                            if dst.get(r, dst.longnames[f]) != v:
                                dst.set(r, dst.longnames[f], v)
            if ps.dirty():
                ps.save(os.path.join(HERE, "..", "save_backups", self.mod_id()))
                n += 1
        return n

    def build_mods(self, tab):
        ttk.Label(tab, text="Modifications", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(tab, text="Changes to the game's start-up and menus. Each one is applied to the game "
                  "files as soon as you tick or untick it (no Save needed).", foreground="#888").pack(anchor="w", pady=(0, 8))
        self.intro_var, self.boot_var, self.anykey_var = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self.postgame_var, self.menus_var = tk.BooleanVar(), tk.BooleanVar()
        for var, text, cmd, note in (
                (self.boot_var, "Skip legal / logo / ESRB screens", self.toggle_boot, "start-up goes straight to Press Start"),
                (self.intro_var, "Skip EA Sports intro video (experimental)", self.toggle_intro, "untick if the game hangs at start"),
                (self.anykey_var, "Any button on Press Start", self.toggle_anykey, "not just START"),
                (self.menus_var, "Faster menus", self.toggle_menus, "screens slide and fade about 2.5x faster"),
                (self.postgame_var, "Faster post-game screens", self.toggle_postgame, "rewards count up faster, 5 s highlights")):
            row = ttk.Frame(tab)
            row.pack(anchor="w", pady=2)
            ttk.Checkbutton(row, text=text, variable=var, command=cmd).pack(side="left")
            ttk.Label(row, text="  " + note, foreground="#888").pack(side="left")
        ttk.Button(tab, text="Reset modifications to stock", command=lambda: self.reset_tab("mods")).pack(anchor="w", pady=10)

    def fill_mods(self):
        root = self.game_root()
        fmv = os.path.join(root, self.INTRO)
        self.intro_var.set(bool(glob.glob(os.path.join(fmv, "EASbrand*.vp6.disabled"))))
        for var, fn in ((self.boot_var, lambda: fe_tweaks.boot_screen_state(root) == "skipped"),
                        (self.anykey_var, lambda: fe_tweaks.any_button_state(root) == "any"),
                        (self.postgame_var, lambda: fe_tweaks.numbers_state(root, fe_tweaks.FAST_POSTGAME) == "on"),
                        (self.menus_var, lambda: fe_tweaks.numbers_state(root, fe_tweaks.FAST_MENUS) == "on")):
            try:
                var.set(fn())
            except Exception:
                var.set(False)

    # Which game files each tab changes (paths under the game folder), for "Reset ... to stock".
    def tab_files(self, which):
        root = self.game_root()
        norm = lambda p: os.path.normcase(os.path.abspath(p))
        if which == "players":    # players and teams: the roster database and the models
            return {norm(self.roster.path), norm(self.model.ast_path)}
        if which == "graphics":
            return {norm(self.model.ast_path)}
        if which == "gameplay":
            return {norm(self.ant.path)} if self.ant else set()
        if which == "rules":
            return {"dir:" + norm(os.path.join(root, "data", "common", "gamemode"))}
        if which == "mods":
            return {"dir:" + norm(os.path.join(root, "data", "xenon", "fe"))}
        return set()

    def reset_tab(self, which):
        if not self.model:
            return
        import jampatch
        want = self.tab_files(which)
        dirs = [w[4:] for w in want if w.startswith("dir:")]
        changed, _disabled = jampatch.changed_files(self.game_root())
        pick = [(rel, orig, cur) for rel, orig, cur in changed
                if os.path.normcase(os.path.abspath(cur)) in want
                or any(os.path.normcase(os.path.abspath(cur)).startswith(d + os.sep) for d in dirs)]
        extra = ""
        if which == "mods" and glob.glob(os.path.join(self.game_root(), self.INTRO, "EASbrand*.vp6.disabled")):
            extra = " and the intro video"
        if not pick and not extra:
            messagebox.showinfo("Reset", "Nothing on this tab differs from the stock game.")
            return
        names = {"players": "players and teams (also models on the Graphics tab)", "graphics": "graphics and models "
                 "(also player models on the Players tab)", "gameplay": "gameplay and animation", "rules": "rules",
                 "mods": "modifications"}
        if not messagebox.askyesno("Reset", "Put the stock %s back?\n\n%d file(s)%s. Unsaved changes on this "
                                   "tab are dropped." % (names[which], len(pick), extra)):
            return
        for _rel, original, current in pick:
            tmp = current + ".new"
            shutil.copy2(original, tmp)
            os.replace(tmp, current)
        if extra:
            for q in glob.glob(os.path.join(self.game_root(), self.INTRO, "EASbrand*.vp6.disabled")):
                os.replace(q, q[: -len(".disabled")])
        # reload what those files feed, keeping other tabs' unsaved edits where they're separate
        if which in ("players", "graphics"):
            self.model = Model(self.model.ast_path)
            self.roster = Roster(self.game_root())
            self.fill_players()
            self.fill_advanced()
        elif which == "gameplay":
            self.fill_dunks()
        elif which == "rules":
            self.fill_rules()
        elif which == "mods":
            self.fill_mods()
        self.status.config(text="Stock %s put back (%d file(s))." % (names[which], len(pick)))

    GFX_SHOW = ["\u2605 Interesting picks", "Everything (all categories)"] + ["  " + c for c in attrib_categories.CATEGORIES]

    def build_advanced(self, tab):
        self.nb.add(tab, text="Graphics & Models")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Show:").pack(side="left")
        self.adv_view = ttk.Combobox(top, state="readonly", width=36, values=self.GFX_SHOW, height=20)
        self.adv_view.current(0)
        self.adv_view.pack(side="left", padx=6)
        self.adv_view.bind("<<ComboboxSelected>>", lambda e: self.adv_fill())
        ttk.Button(top, text="Reset graphics & models to stock", command=lambda: self.reset_tab("graphics")).pack(side="right")
        ttk.Label(tab, text="How the game looks (ATTRIBDB): models, uniforms, courts, crowd, HUD, lighting, colours - "
                  "plus the fire meter. Lists are comma separated; unnamed fields show as #hash. "
                  "Player bodies/jerseys/shoes are easier in the Players tab.", foreground="#888").pack(anchor="w", pady=4)
        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.adv_search = tk.StringVar()
        self.adv_search.trace_add("write", lambda *a: self.adv_fill())
        ttk.Entry(left, textvariable=self.adv_search).pack(fill="x")
        self.adv_list = tk.Listbox(left, width=46, exportselection=False)
        self.adv_list.pack(fill="y", expand=True)
        self.adv_list.bind("<<ListboxSelect>>", lambda e: self.adv_show())
        holder = ttk.Frame(body)
        holder.pack(side="left", fill="both", expand=True, padx=10)
        canvas = tk.Canvas(holder, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        self.adv_frame = ttk.Frame(canvas)
        self.adv_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.adv_frame, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def fill_advanced(self):
        m = self.model
        by_class = attrib_edit.numeric_classes(m)
        self.adv_entries = []  # (entry name, class name, vlt offset, category)
        self.adv_lookup = {}
        for ck, colls in by_class.items():
            cn = m.v.n(ck)
            for name, off in colls:
                self.adv_entries.append((name, cn, off, attrib_categories.category(cn, name)))
                self.adv_lookup[(cn, name)] = off
        self.adv_entries.sort(key=lambda x: (x[3], x[0].lower()))
        # stock values, for comparison in the picks view
        import types
        backup = m.ast_path + ".original"
        if os.path.exists(backup):
            a = Archive(backup)
            blobs = {e["name"]: attribdb_io.read_entry(a, e) for e in a.entries}
            self.adv_stock = types.SimpleNamespace(data=blobs["ATTRIBDB_BIN"], vdata=blobs["ATTRIBDB_VLT"])
        else:
            self.adv_stock = types.SimpleNamespace(data=bytes(m.data), vdata=bytes(m.vdata))
        self.adv_fill()

    def adv_mode(self):
        i = max(self.adv_view.current(), 0)
        if i == 0:
            return "picks", None
        return "browse", (None if i == 1 else attrib_categories.CATEGORIES[i - 2])

    def adv_fill(self):
        if not self.model or not hasattr(self, "adv_entries"):
            return
        q = self.adv_search.get().lower()
        mode, cat = self.adv_mode()
        if mode == "picks":
            groups = list(dict.fromkeys(g for g, *_ in attrib_categories.PICKS))
            self.adv_shown = [(g, None) for g in groups if q in g.lower()]
        else:
            self.adv_shown = [("%s  [%s]" % (n, cn), off) for n, cn, off, c in self.adv_entries
                              if (cat is None or c == cat) and q in ("%s %s" % (n, cn)).lower()]
        self.adv_list.delete(0, "end")
        for label, _o in self.adv_shown:
            self.adv_list.insert("end", label)
        for w in self.adv_frame.winfo_children():
            w.destroy()

    def _adv_row(self, r, label, val, note="", stock=None):
        ttk.Label(self.adv_frame, text=label).grid(row=r, column=0, sticky="w", padx=(0, 8))
        var = tk.StringVar(value=val.read(self.model))
        e = ttk.Entry(self.adv_frame, textvariable=var, width=max(12, min(60, len(var.get()) + 4)))
        e.grid(row=r, column=1, sticky="w", pady=1)
        col = 2
        if stock is not None:
            ttk.Label(self.adv_frame, text=stock, foreground="#888").grid(row=r, column=col, sticky="w", padx=6)
            col += 1
        ttk.Label(self.adv_frame, text=note, foreground="#555").grid(row=r, column=col, sticky="w", padx=6)
        for ev in ("<Return>", "<FocusOut>"):
            e.bind(ev, lambda _e, val=val, var=var: self.adv_change(val, var))

    def adv_show(self):
        for w in self.adv_frame.winfo_children():
            w.destroy()
        s = self.adv_list.curselection()
        if not s:
            return
        label, off = self.adv_shown[s[0]]
        mode, _cat = self.adv_mode()
        ttk.Label(self.adv_frame, text=label, font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=4, sticky="w")
        r = 1
        if mode == "picks":
            for c, h in enumerate(["Setting", "Value", "Stock", "What it does"]):
                ttk.Label(self.adv_frame, text=h, font=("Segoe UI", 9, "bold")).grid(row=r, column=c, sticky="w", padx=4)
            r += 1
            for g, lab, cn, en, field, note in attrib_categories.PICKS:
                if g != label:
                    continue
                eoff = self.adv_lookup.get((cn, en))
                vals = [v for v in attrib_edit.values(self.model, eoff) if v.label == field] if eoff is not None else []
                if not vals:
                    continue
                self._adv_row(r, lab, vals[0], note, stock=vals[0].read(self.adv_stock))
                r += 1
            return
        vals = attrib_edit.values(self.model, off)
        parent = struct.unpack_from(">I", self.model.v.vlt, off + 8)[0]
        if parent:
            ttk.Label(self.adv_frame, text="inherits from " + self.model.v.n(parent), foreground="#888").grid(
                row=r, column=0, columnspan=3, sticky="w")
            r += 1
        if not vals:
            ttk.Label(self.adv_frame, text="No editable numbers here (only references/text, or everything is inherited).",
                      foreground="#888").grid(row=r, column=0, columnspan=3, sticky="w")
        for val in vals:
            kind = val.kind + (" list" if len(val.offsets) > 1 and val.kind not in attrib_edit.VECTORS else "")
            self._adv_row(r, val.label, val, kind)
            r += 1

    def adv_change(self, val, var):
        old = val.read(self.model)
        if var.get().strip() == old:
            return
        try:
            val.write(self.model, var.get())
            self.status.config(text="%s: %s -> %s (not saved)" % (val.label, old, val.read(self.model)))
        except ValueError as ex:
            messagebox.showerror("Invalid value", str(ex))
        var.set(val.read(self.model))

    QUICK_VIEWS = ["\u2605 Interesting picks", "Move choices (which dunk / layup / shot plays)", "Dunk speed & height",
                   "Main tuning values"]
    SHOW = QUICK_VIEWS + ["Everything (all categories)"] + ["  " + c for c in ant_categories.CATEGORIES]

    def dk_mode(self):
        """(mode, category): mode 0-2 = quick views, 3 = asset browser filtered by category (None = all)."""
        i = max(self.dk_view.current(), 0)
        if i == 0:
            return 4, None
        if i < 4:
            return i - 1, None
        return 3, (None if i == 4 else ant_categories.CATEGORIES[i - 5])

    def build_dunks(self, tab):
        self.nb.add(tab, text="Gameplay & Animation")
        self.ant = None
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Show:").pack(side="left")
        self.dk_view = ttk.Combobox(top, state="readonly", width=40, values=self.SHOW, height=30)
        self.dk_view.pack(side="left", padx=6)
        self.dk_view.bind("<<ComboboxSelected>>", lambda e: self.dk_fill())
        ttk.Label(top, text="   All dunks:  speed").pack(side="left")
        self.dk_all_speed = tk.StringVar(value="0.5")
        ttk.Entry(top, textvariable=self.dk_all_speed, width=6).pack(side="left")
        ttk.Button(top, text="Set", command=lambda: self.dk_all("speed")).pack(side="left", padx=(2, 10))
        ttk.Label(top, text="height x").pack(side="left")
        self.dk_all_height = tk.StringVar(value="1.0")
        ttk.Entry(top, textvariable=self.dk_all_height, width=6).pack(side="left")
        ttk.Button(top, text="Set", command=lambda: self.dk_all("height")).pack(side="left", padx=2)
        ttk.Button(top, text="Reset gameplay to stock", command=lambda: self.reset_tab("gameplay")).pack(side="right")
        ttk.Label(tab, text="Stock dunk speed is 0.5 (lower = floatier hang time). Height x1.0 = stock arc; "
                  "bigger = higher (experimental). Changes are saved with the main Save button.",
                  foreground="#888").pack(anchor="w", pady=4)
        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.dk_search = tk.StringVar()
        self.dk_search.trace_add("write", lambda *a: self.dk_fill(keep=True))
        ttk.Entry(left, textvariable=self.dk_search).pack(fill="x")
        self.dk_list = tk.Listbox(left, width=46, exportselection=False)
        self.dk_list.pack(fill="y", expand=True)
        self.dk_list.bind("<<ListboxSelect>>", lambda e: self.dk_show())
        holder = ttk.Frame(body)
        holder.pack(side="left", fill="both", expand=True, padx=10)
        canvas = tk.Canvas(holder, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        self.dk_frame = ttk.Frame(canvas)
        self.dk_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.dk_frame, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def fill_dunks(self):
        try:
            self.ant = ant_edit.AntFile(self.game_root())
        except Exception as ex:
            self.ant = None
            self.status.config(text="Gameplay & Animation tab unavailable: %s" % ex)
            return
        if self.dk_view.current() < 0:
            self.dk_view.current(0)  # Interesting picks
        self.dk_fill()

    def dk_items(self):
        a, (v, cat) = self.ant, self.dk_mode()
        if v == 4:
            groups = []
            for g, *_ in interesting.PICKS:
                if g not in groups:
                    groups.append(g)
            return [(g, g) for g in groups]
        if v == 0:
            return [(c, c) for c in a.choosers if a.choosers[c]]
        if v == 1:
            return [(c, c) for c in a.clip_names()]
        if v == 3:
            if not hasattr(self, "_all_assets"):
                self._all_assets = [(t, nm, off, n, ant_categories.category(t, nm)) for t, nm, off, n in a.all_assets()]
            return [("%s  [%s]  (%d)" % (name, typ, n), off) for typ, name, off, n, c in self._all_assets
                    if cat is None or c == cat]
        return [(k, k) for k in a.tuning]

    def dk_fill(self, keep=False):
        if not self.ant:
            return
        q = self.dk_search.get().lower()
        self.dk_shown = [(label, key) for label, key in self.dk_items() if q in label.lower()]
        self.dk_list.delete(0, "end")
        for label, _k in self.dk_shown:
            self.dk_list.insert("end", label)
        if not keep:
            for w in self.dk_frame.winfo_children():
                w.destroy()

    def dk_row(self, r, label, value, commit, width=10, values=None, note=""):
        ttk.Label(self.dk_frame, text=label).grid(row=r, column=0, sticky="w", padx=(0, 8))
        var = tk.StringVar(value=value)
        if values is not None:
            w = ttk.Combobox(self.dk_frame, textvariable=var, values=values, width=40)
            w.bind("<<ComboboxSelected>>", lambda e: commit(var))
        else:
            w = ttk.Entry(self.dk_frame, textvariable=var, width=width)
        w.grid(row=r, column=1, sticky="w", pady=1)
        for ev in ("<Return>", "<FocusOut>"):
            w.bind(ev, lambda e: commit(var))
        if values is None and INT_RE.fullmatch(str(value).strip()):
            plus_minus(self.dk_frame, var, lambda: commit(var)).grid(row=r, column=3, sticky="w", padx=(2, 0))
        if note:
            ttk.Label(self.dk_frame, text=note, foreground="#888").grid(row=r, column=2, sticky="w", padx=6)
        return var

    def dk_show(self):
        for w in self.dk_frame.winfo_children():
            w.destroy()
        s = self.dk_list.curselection()
        if not s or not self.ant:
            return
        a, key = self.ant, self.dk_shown[s[0]][1]
        v = self.dk_mode()[0]
        ttk.Label(self.dk_frame, text=key, font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        r = 1
        if v == 4:
            a._load_clips()  # also loads the stock copy
            for c, h in enumerate(["Setting", "Value", "Stock", "What it does"]):
                ttk.Label(self.dk_frame, text=h, font=("Segoe UI", 9, "bold")).grid(row=r, column=c, sticky="w", padx=4)
            r += 1
            for g, label, off, kind, note in interesting.PICKS:
                if g != key:
                    continue
                ttk.Label(self.dk_frame, text=label).grid(row=r, column=0, sticky="w", padx=4)
                var = tk.StringVar(value=a.value(kind, off))
                cell = ttk.Frame(self.dk_frame)
                cell.grid(row=r, column=1, sticky="w", padx=4, pady=1)
                e = ttk.Entry(cell, textvariable=var, width=10)
                e.pack(side="left")
                commit = (lambda kind=kind, off=off, var=var: self.dk_set(lambda: a.set_value(kind, off, var.get()), "value"))
                for ev in ("<Return>", "<FocusOut>"):
                    e.bind(ev, lambda _e, commit=commit: commit())
                if INT_RE.fullmatch(str(var.get()).strip()):
                    plus_minus(cell, var, commit).pack(side="left", padx=(2, 0))
                stock = struct.unpack_from(ant_edit.KINDS[kind], a.stock, off)[0]
                ttk.Label(self.dk_frame, text=("%g" % stock), foreground="#888").grid(row=r, column=2, sticky="w", padx=4)
                ttk.Label(self.dk_frame, text=note, foreground="#555").grid(row=r, column=3, sticky="w", padx=4)
                r += 1
        elif v == 0:
            users = [p for p, cs in a.packages.items() if key in cs]
            ttk.Label(self.dk_frame, text="Used by: " + ", ".join(users), foreground="#555", wraplength=700,
                      justify="left").grid(row=r, column=0, columnspan=3, sticky="w", pady=(0, 6))
            r += 1
            ttk.Label(self.dk_frame, text="Weight (0 = never)", font=("Segoe UI", 9, "bold")).grid(row=r, column=0, sticky="w")
            ttk.Label(self.dk_frame, text="Dunk", font=("Segoe UI", 9, "bold")).grid(row=r, column=1, sticky="w")
            r += 1
            for e in a.choosers[key]:
                wv = tk.StringVar(value="%g" % a.weight(e))
                we = ttk.Entry(self.dk_frame, textvariable=wv, width=8)
                we.grid(row=r, column=0, sticky="w", pady=1)
                for ev in ("<Return>", "<FocusOut>"):
                    we.bind(ev, lambda _e, e=e, wv=wv: self.dk_set(lambda: a.set_weight(e, wv.get()), "weight"))
                if a.can_swap(e):
                    cv = tk.StringVar(value=a.clip(e))
                    cb = ttk.Combobox(self.dk_frame, textvariable=cv, values=a.dunk_clips, width=44, state="readonly")
                    cb.grid(row=r, column=1, sticky="w")
                    cb.bind("<<ComboboxSelected>>", lambda _e, e=e, cv=cv: self.dk_set(lambda: a.set_clip(e, cv.get()), "dunk"))
                    if a.clip(e) != e.stock_clip:
                        ttk.Label(self.dk_frame, text="was " + e.stock_clip, foreground="#888").grid(row=r, column=2, sticky="w", padx=6)
                else:
                    ttk.Label(self.dk_frame, text="%s  (%s)" % (a.clip(e), e.kind.replace("Asset", "")),
                              foreground="#555").grid(row=r, column=1, sticky="w")
                r += 1
        elif v == 1:
            sp = a.speed(key)
            if sp is not None:
                self.dk_row(r, "Playback speed", "%g" % sp,
                            lambda var: self.dk_set(lambda: a.set_speed(key, var.get()), "speed"), note="stock 0.5")
                r += 1
            h = a.height(key)
            if h is not None:
                self.dk_row(r, "Height x", "%g" % round(h, 3),
                            lambda var: self.dk_set(lambda: a.set_height(key, var.get()), "height"), note="1.0 = stock arc (experimental)")
                r += 1
            for field, off in sorted(a.clip_scalars(key).items()):
                self.dk_row(r, field, a.value("f32", off),
                            lambda var, off=off: self.dk_set(lambda: a.set_value("f32", off, var.get()), "value"))
                r += 1
        elif v == 3:
            label = self.dk_shown[s[0]][0]
            self.dk_frame.grid_slaves(row=0, column=0)[0].config(text=label)
            fv = getattr(self, "dk_field_filter", None)
            like = fv.get() if fv else ""
            ttk.Label(self.dk_frame, text="Field filter:").grid(row=r, column=0, sticky="w")
            self.dk_field_filter = tk.StringVar(value=like)
            fe = ttk.Entry(self.dk_frame, textvariable=self.dk_field_filter, width=24)
            fe.grid(row=r, column=1, sticky="w")
            fe.bind("<Return>", lambda e: self.dk_show())
            r += 1
            total, rows = a.all_fields(key, 400, like)
            if total > len(rows):
                ttk.Label(self.dk_frame, text="showing %d of %d values - type in the field filter and press Enter"
                          % (len(rows), total), foreground="#a50").grid(row=r, column=0, columnspan=3, sticky="w")
                r += 1
            for field, kind, off in rows:
                self.dk_row(r, field, a.value(kind, off),
                            lambda var, kind=kind, off=off: self.dk_set(lambda: a.set_value(kind, off, var.get()), "value"),
                            note="%s  @0x%x" % (kind, off))
                r += 1
        else:
            for field, kind, off in a.tuning[key]:
                self.dk_row(r, field, a.value(kind, off),
                            lambda var, kind=kind, off=off: self.dk_set(lambda: a.set_value(kind, off, var.get()), "value"),
                            note=kind)
                r += 1

    def dk_set(self, fn, what):
        try:
            fn()
            self.status.config(text="Gameplay & Animation: %s changed (not saved)" % what)
        except (ValueError, KeyError) as ex:
            messagebox.showerror("Invalid value", str(ex))
        self.dk_show()

    def dk_all(self, what):
        if not self.ant:
            return
        a = self.ant
        try:
            val = float((self.dk_all_speed if what == "speed" else self.dk_all_height).get())
        except ValueError:
            messagebox.showerror("Invalid value", "Enter a number")
            return
        n = 0
        for c in a.clip_names():
            if not c.startswith("dunk_"):
                continue
            if what == "speed" and a.speed(c) is not None:
                a.set_speed(c, val)
                n += 1
            elif what == "height" and a.height(c) is not None:
                a.set_height(c, val)
                n += 1
        self.status.config(text="%s set to %g on %d dunk animations (not saved)" % (what, val, n))
        self.dk_show()

    def build_teams(self, tab):
        self.tlistbox = tk.Listbox(tab, width=32, exportselection=False)
        self.tlistbox.pack(side="left", fill="y")
        self.tlistbox.bind("<<ListboxSelect>>", lambda e: self.show_team())
        right = ttk.Frame(tab, padding=(10, 0))
        right.pack(side="left", fill="both", expand=True)
        self.team_title = ttk.Label(right, text="", font=("Segoe UI", 12, "bold"))
        self.team_title.pack(anchor="w")
        self.team_grid = FieldGrid(right, TEAM_FIELDS, columns=1, widths={"City": 26, "Name": 26})
        self.team_grid.pack(anchor="w", pady=6)
        self.team_grid.on_change = self.change_team
        ttk.Label(right, text="Players on this team", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 0))
        box = ttk.Frame(right)
        box.pack(anchor="w", fill="x")
        self.team_plist = tk.Listbox(box, width=46, height=12, exportselection=False)
        self.team_plist.pack(side="left")
        acts = ttk.Frame(box, padding=(8, 0))
        acts.pack(side="left", anchor="n")
        ttk.Label(acts, text="Move the selected player to:").pack(anchor="w")
        self.team_move_to = ttk.Combobox(acts, state="readonly", width=32)
        self.team_move_to.pack(anchor="w")
        ttk.Button(acts, text="Move", command=self.team_move_out).pack(anchor="w", pady=(2, 10))
        ttk.Label(acts, text="Add a player to this team:").pack(anchor="w")
        self.team_add_pick = ttk.Combobox(acts, state="readonly", width=32)
        self.team_add_pick.pack(anchor="w")
        ttk.Button(acts, text="Add", command=self.team_add_in).pack(anchor="w", pady=(2, 0))
        ttk.Label(right, text="Moves change the player's team (not saved until you Save). Team 99 hides a player.",
                  foreground="#888").pack(anchor="w")
        share = ttk.Frame(right)
        share.pack(anchor="w", pady=(10, 0))
        ttk.Button(share, text="Export this team...", command=self.export_team).pack(side="left")
        ttk.Button(share, text="Import teams...", command=self.import_teams).pack(side="left", padx=6)
        ttk.Button(share, text="New team...", command=lambda: NewTeamDialog(self)).pack(side="left")
        ttk.Label(right, text="A team exports to a folder you can edit (team.json, pictures, sounds) and share; "
                  "import puts teams into empty slots or in place of teams you pick.", foreground="#888",
                  wraplength=560).pack(anchor="w")
        ttk.Button(right, text="Reset players & teams to stock", command=lambda: self.reset_tab("players")).pack(anchor="w")

    def team_sel(self):
        s = self.tlistbox.curselection()
        return self.roster.team_rows[self.tlistbox.get(s[0])] if s else None

    def show_team(self):
        row = self.team_sel()
        if row is None:
            return
        tm = self.roster.tm
        vals = {f: tm.get(row, f) for f in TEAM_FIELDS}
        for c in ("PrimaryColour", "SecondaryColour"):
            vals[c] = "0x%06X" % vals[c]
        self.team_title.config(text=self.tlistbox.get(self.tlistbox.curselection()[0]))
        self.team_grid.load(vals)
        tid = tm.get(row, "ID")
        self.fill_team_players(tid)

    def fill_team_players(self, tid):
        r = self.roster
        self.team_plist.delete(0, "end")
        for label in sorted((l for l, x in r.rows.items() if r.p.get(x, "TeamId") == tid), key=str.lower):
            self.team_plist.insert("end", label)
        teams = [r.teams[k] for k in sorted(r.teams)]
        self.team_move_to["values"] = teams
        if not self.team_move_to.get():
            self.team_move_to.set(r.teams.get(99, ""))
        self.team_add_pick["values"] = sorted((l for l, x in r.rows.items() if r.p.get(x, "TeamId") != tid), key=str.lower)

    def _team_id_of(self, label):
        return int(label.split()[0])

    def team_move_out(self):
        s = self.team_plist.curselection()
        dest = self.team_move_to.get()
        if not s or not dest:
            return
        label = self.team_plist.get(s[0])
        self.roster.p.set(self.roster.rows[label], "TeamId", self._team_id_of(dest))
        self.roster.refresh_rows()
        self.after_team_change("%s moved to %s (not saved)" % (label.split("  [")[0], dest))

    def team_add_in(self):
        row = self.team_sel()
        label = self.team_add_pick.get()
        if row is None or not label or label not in self.roster.rows:
            return
        tid = self.roster.tm.get(row, "ID")
        self.roster.p.set(self.roster.rows[label], "TeamId", tid)
        self.roster.refresh_rows()
        self.team_add_pick.set("")
        self.after_team_change("%s added to %s (not saved)" % (label.split("  [")[0], self.roster.teams.get(tid, tid)))

    def after_team_change(self, msg):
        row = self.team_sel()
        if row is not None:
            self.fill_team_players(self.roster.tm.get(row, "ID"))
        self.fill_players()
        self.status.config(text=msg)

    def change_team(self, field, val):
        row = self.team_sel()
        if row is None:
            return
        tm = self.roster.tm
        try:
            cur = tm.get(row, field)
            if field in ("PrimaryColour", "SecondaryColour") and int(str(val), 0) == cur:
                return
            if str(cur) == str(val):
                return
            tm.set(row, field, val)
            self.teams_changed.add(tm.get(row, "ID"))
            self.status.config(text="team %s -> %s (not saved)" % (field, val))
        except ValueError as ex:
            messagebox.showerror("Invalid value", str(ex))
        self.show_team()

    # ------------------------------------------------------------- team packs
    def export_team(self):
        from tkinter import filedialog
        import teampack
        row = self.team_sel()
        if row is None:
            messagebox.showinfo("Export team", "Pick a team on the left first.")
            return
        tm = self.roster.tm
        tid = tm.get(row, "ID")
        name = teampack.slug("%s %s" % (tm.get(row, "City"), tm.get(row, "Name")))
        use_game = messagebox.askyesnocancel(
            "Export team", "Use the game's own players where it has them?\n\n"
            "Yes: a player the base game also has (same name) is written as \"game_player\": his model, "
            "face, body and shoes come from the game the team goes into, and only the uniform is "
            "carried - a smaller pack. (In team.json you can still give any of his pictures or model "
            "settings yourself; those win.)\n\nNo: everything this game/mod shows is carried.")
        if use_game is None:
            return
        parent = filedialog.askdirectory(title="Export %s into which folder?" % name)
        if not parent:
            return
        out = os.path.join(parent, name)
        if os.path.exists(out) and os.listdir(out) and not messagebox.askyesno(
                "Export team", "%s already exists. Write over it?" % out):
            return
        self._job(lambda say: teampack.export(self.game_root(), tid, out, say=say, game_players=use_game),
                  lambda _r: messagebox.showinfo("Export team", "Exported to\n%s\n\nEdit team.json and the pictures "
                                                 "freely; zip the folder (or rename the zip .jamteam) to share it." % out))

    def _job(self, work, done, title="Working..."):
        """work(say) on a thread, the status line kept up to date; done(result) back on the UI thread."""
        import threading

        def say(text):
            self.after(0, lambda: self.status.config(text=str(text)[:160]))

        def run():
            try:
                res = work(say)
                self.after(0, lambda: done(res))
            except Exception as ex:
                self.after(0, lambda ex=ex: messagebox.showerror("Teams", str(ex)))
        self.status.config(text=title)
        threading.Thread(target=run, daemon=True).start()

    def add_team_now(self, folder):
        """Put a team folder into the open game/mod at once: an empty slot (room made from
        aliens / JAMbots if needed); with no empty slot, the Import dialog to pick a team."""
        import teampack
        if not self.model:
            messagebox.showinfo("Add team", "Made %s. Pick a game or mod, then Import teams..." % folder)
            return
        if self.dirty():
            messagebox.showinfo("Add team", "Made %s.\nSave (or reload) your changes, then Import teams... "
                                "to add it." % folder)
            return
        pack = teampack.Pack(folder)
        root = self.game_root()

        def work(say):
            g = teampack.Game(root, say=lambda t: None)
            empty = g.empty_teams()
            if not empty:
                return None
            g.put(pack, empty[0], g.plan(pack, empty[0], auto=True))
            g.save()
            return g.report

        def done(report):
            if report is None:
                ImportDialog(self, [pack])
                return
            where = self.tlist[self.target.current()][0]
            self.model = self.roster = self.ruleset = self.ant = None
            self.load()
            messagebox.showinfo("Add team", "%s is in %s now (it shows from the game's next start).\n\n%s\n\n"
                                "Its folder stays at %s: edit it and Import again to update the team."
                                % (pack.title, where, "\n".join(report), folder))
        self._job(work, done, "Adding %s..." % pack.title)

    def import_teams(self):
        import teampack
        from tkinter import filedialog
        if self.dirty():
            messagebox.showinfo("Import teams", "Save (or reload) your changes first: importing writes the game's files.")
            return
        whole = messagebox.askyesnocancel("Import teams", "Import a whole folder of teams?\n\nYes: pick a folder "
                                          "holding team folders / .jamteam files.\nNo: pick one or more .jamteam "
                                          "files (or a team folder's team.json).")
        if whole is None:
            return
        if whole:
            d = filedialog.askdirectory(title="Folder of teams")
            paths = [d] if d else []
        else:
            picked = filedialog.askopenfilenames(title="Team packs", filetypes=[
                ("Team packs", "*.jamteam *.zip team.json"), ("All files", "*.*")])
            paths = [os.path.dirname(x) if os.path.basename(x).lower() == "team.json" else x for x in picked]
        if not paths:
            return
        try:
            packs = teampack.find_packs(paths)
        except Exception as ex:
            messagebox.showerror("Import teams", str(ex))
            return
        if not packs:
            messagebox.showinfo("Import teams", "No team packs found there.")
            return
        ImportDialog(self, packs)

    # ------------------------------------------------------------- textures
    def open_textures(self):
        if not self.model:
            messagebox.showinfo("Textures", "Pick the base game or a mod first.")
            return
        try:
            import texture_browser
        except ImportError as ex:
            messagebox.showerror("Textures", "The texture browser needs Pillow (run with the .venv Python).\n%s" % ex)
            return
        texture_browser.Browser(self, self.model.ast_path[: -len(REL)])

    # -------------------------------------------------------------- patches
    def open_patches(self):
        if not self.model:
            messagebox.showinfo("Patches", "Pick the base game or a mod first.")
            return
        import patch_window
        label = self.tlist[self.target.current()][0]
        mods = [(name[len("Mod: "):], path[: -len(REL)]) for name, path in self.tlist if name.startswith("Mod: ")]
        patch_window.PatchWindow(self, GAME, self.game_root(), label, mods)

    def open_live(self):
        if not self.model:
            messagebox.showinfo("Live", "Pick the game or mod you're playing first.")
            return
        import live_panel
        live_panel.LivePanel(self, self.game_root())

    def reload_after_patch(self):
        self.model = self.roster = self.ruleset = self.ant = None
        self.load()

    # ---------------------------------------------------------------- mods
    def new_mod(self, name=None):
        """A new mod: the base game as it is now (newmod.py, hard links: no space), listed for
        the game's mod picker; then it's opened here to change."""
        from tkinter import simpledialog
        import newmod
        import teampack
        if name is None:
            name = simpledialog.askstring("New mod", "A name for the new mod (it starts as the base game):",
                                          parent=self)
        name = " ".join((name or "").split())
        if not name:
            return
        mod_id = teampack.slug(name).lower()
        if os.path.exists(os.path.join(GAME, "mods", mod_id)):
            messagebox.showinfo("New mod", "There is a mod called %s already." % mod_id)
            return
        if self.dirty() and not messagebox.askyesno("Unsaved", "Discard unsaved changes?"):
            return

        def done(dst):
            self.tlist = targets()
            self.target["values"] = [t[0] for t in self.tlist]
            want = os.path.join(dst, REL)
            i = next((k for k, (_n, pth) in enumerate(self.tlist) if os.path.normcase(pth) == os.path.normcase(want)), 0)
            self.target.current(i)
            self.model = self.roster = None
            self.load()
            self.status.config(text="New mod %s: change it here; the game's mod picker (LT+Y on the main menu) "
                               "starts it." % name)
        self._job(lambda say: newmod.create(GAME, mod_id, name, say=say), done, "Making the mod %s..." % name)

    # ---------------------------------------------------------------- common
    def dirty(self):
        return bool((self.model and self.model.dirty()) or (self.roster and self.roster.dirty())
                    or (getattr(self, "ruleset", None) and self.ruleset.dirty())
                    or (getattr(self, "ant", None) and self.ant.dirty())
                    or getattr(self, "music_dirty", False))

    def load(self):
        if self.dirty() and not messagebox.askyesno("Unsaved", "Discard unsaved changes?"):
            return
        name, path = self.tlist[self.target.current()]
        root = path[: -len(REL)]
        self.status.config(text="Loading %s ..." % name)
        self.update()
        self.model = Model(path)
        self.roster = Roster(root)
        for f, cb in self.boxes.items():
            cb["values"] = self.model.choices[f]
        for f in PACKAGES:
            self.ratings.widgets[f]["values"] = self.roster.packages[f]
        self.details.widgets["TeamId"]["values"] = [self.roster.teams[k] for k in sorted(self.roster.teams)]
        models = sorted(self.model.players)
        self.details.widgets["AttribKey"]["values"] = models
        self.details.widgets["ReflectionKey"]["values"] = sorted(
            self.model.v.n(k) for k in self._reflections())
        self.fill_players()
        self.tlistbox.delete(0, "end")
        for label in sorted(self.roster.team_rows, key=lambda l: int(l.split()[0])):
            self.tlistbox.insert("end", label)
        self.fill_saves()
        self.fill_rules()
        self.music_dirty = False
        self.teams_changed = set()
        self.fill_music()
        self.fill_classic()
        self.fill_mods()
        self.fill_advanced()
        self.fill_dunks()
        self.slots_lbl.config(text="%d free slots" % len(self.roster.free_slots()))
        self.status.config(text="%s: %d players, %d teams, %d models" % (
            name, len(self.roster.rows), len(self.roster.team_rows), len(self.model.players)))

    def _reflections(self):
        out = []
        for _k, t, _s, off in self.model.v.exports:
            if t == T_COLL:
                key, ck = struct.unpack_from(">II", self.model.v.vlt, off)
                if ck == PLAYER_CLASS and self.model.v.n(key).endswith("_r"):
                    out.append(key)
        return out

    def save(self):
        if not self.dirty():
            self.status.config(text="Nothing to save.")
            return
        try:
            if self.model.dirty():
                self.model.save()
            if getattr(self, "music_dirty", False):
                for r, (v, _pl) in self.music_vars.items():
                    if self.music_table.get(r, "InPlayList") != int(v.get()):
                        self.music_table.set(r, "InPlayList", int(v.get()))
            if self.roster.dirty():
                self.roster.save()
            teams_note = ""
            if self.teams_changed:
                teams_note = " Team details also went into %d progress save(s)." % self.save_teams_to_saves()
                self.teams_changed = set()
            if getattr(self, "music_dirty", False):
                n = self.save_music_to_saves()
                self.music_dirty = False
                self.status.config(text="Music saved to the game and %d progress save(s)." % n)
            if self.ruleset and self.ruleset.dirty():
                self.ruleset.save()
            if self.ant and self.ant.dirty():
                self.ant.save()
        except Exception as ex:
            messagebox.showerror("Save failed", str(ex))
            return
        self.status.config(text="Saved. Restart the game (or reload the mod) to see it." + teams_note)

    def restore(self):
        if not self.model:
            return
        import jampatch
        changed, _disabled = jampatch.changed_files(self.game_root())
        if not changed:
            messagebox.showinfo("Restore", "Nothing in this game/mod differs from its originals.")
            return
        if not messagebox.askyesno("Restore", "Put back the original version of %d changed file(s) in this game/mod?\n"
                                   "(Players, teams, rules, gameplay, textures, menus and anything a patch "
                                   "changed. The intro-video setting is separate.)" % len(changed)):
            return
        for _rel, original, current in changed:
            tmp = current + ".new"
            shutil.copy2(original, tmp)
            os.replace(tmp, current)  # a new file, so nothing hard-linked to the old one changes
        self.model = self.roster = self.ruleset = self.ant = None
        self.load()
        self.status.config(text="Restored %d file(s) to their originals." % len(changed))

    def quit_app(self):
        if self.dirty() and not messagebox.askyesno("Unsaved", "Quit without saving?"):
            return
        self.destroy()


class NewTeamDialog(tk.Toplevel):
    """A new team folder: name, colours, an optional logo and players - teampack.new_team makes
    the art and jerseys; then edit the folder as you like and Import it."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("New team")
        self.transient(app)
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        self.vars = {}
        rows = [("City", "Sydney"), ("Name", "Sharks"), ("Short (scoreboard, jersey)", "SYD")]
        for i, (label, default) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=default)
            ttk.Entry(f, textvariable=v, width=30).grid(row=i, column=1, sticky="w")
            self.vars[label] = v
        self.colours = {}
        for j, (label, default) in enumerate((("Main colour", "#0B6E8C"), ("Second colour", "#F2A900"))):
            r = len(rows) + j
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=default)
            sw = tk.Label(f, width=4, bg=default, relief="groove")
            sw.grid(row=r, column=1, sticky="w")
            ttk.Button(f, text="Pick...", command=lambda v=v, sw=sw: self.pick(v, sw)).grid(row=r, column=1, padx=40,
                                                                                           sticky="w")
            self.colours[label] = v
        r = len(rows) + 2
        ttk.Label(f, text="Logo (optional, a PNG)").grid(row=r, column=0, sticky="w", pady=2)
        self.logo = tk.StringVar()
        ttk.Entry(f, textvariable=self.logo, width=30).grid(row=r, column=1, sticky="w")
        ttk.Button(f, text="...", width=3, command=self.pick_logo).grid(row=r, column=2, sticky="w")
        pf = ttk.LabelFrame(f, text="Players", padding=6)
        pf.grid(row=r + 1, column=0, columnspan=3, sticky="we", pady=(8, 0))
        ttk.Label(pf, text="Based on (a player in the game - type to search):").grid(row=0, column=0, sticky="w")
        self.all_players = self._game_players()
        self.base_pick = ttk.Combobox(pf, width=34, values=self.all_players)
        self.base_pick.grid(row=1, column=0, sticky="w")
        self.base_pick.bind("<KeyRelease>", self._filter)
        ttk.Label(pf, text="New player's name (empty: use him as he is):").grid(row=0, column=1, sticky="w",
                                                                                padx=(10, 0))
        self.new_name = tk.StringVar()
        ttk.Entry(pf, textvariable=self.new_name, width=26).grid(row=1, column=1, sticky="w", padx=(10, 0))
        ttk.Button(pf, text="Add", command=self.add_player).grid(row=1, column=2, padx=6)
        self.plist = tk.Listbox(pf, width=70, height=6)
        self.plist.grid(row=2, column=0, columnspan=2, sticky="we", pady=(6, 0))
        ttk.Button(pf, text="Remove", command=self.remove_player).grid(row=2, column=2, sticky="n", padx=6, pady=(6, 0))
        ttk.Label(pf, text="A new player gets the look, size and ratings of the one he's based on, and his own "
                  "name; change his ratings and pictures in the team folder afterwards. At least 2 players.",
                  foreground="#888", wraplength=520).grid(row=3, column=0, columnspan=3, sticky="w")
        self.entries = []
        b = ttk.Frame(f)
        b.grid(row=r + 3, column=0, columnspan=3, sticky="e", pady=(8, 0))
        ttk.Button(b, text="Create and add", command=self.create).pack(side="left")
        ttk.Button(b, text="Close", command=self.destroy).pack(side="left", padx=6)

    def _game_players(self):
        import teampack
        r = Roster(GAME)
        names = set()
        for x in r.p.t.rows():
            if r.p.get(x, "Deleted"):
                continue
            n = " ".join(("%s %s" % (r.p.get(x, "FirstName"), r.p.get(x, "LastName"))).split())
            if n and not str(r.p.get(x, "AttribKey")).startswith(("stickman", "jambot", "roswell")):
                names.add(n)
        return sorted(names, key=str.lower)

    def _filter(self, _e=None):
        t = self.base_pick.get().lower()
        self.base_pick["values"] = [n for n in self.all_players if t in n.lower()] or self.all_players

    def add_player(self):
        base = self.base_pick.get().strip()
        if base not in self.all_players:
            messagebox.showinfo("New team", "Pick the player he's based on from the list (type part of a name, "
                                "then choose).", parent=self)
            return
        new = " ".join(self.new_name.get().split())
        self.entries.append("%s=%s" % (new, base) if new else base)
        self.plist.insert("end", "%s  (based on %s)" % (new, base) if new else "%s  (the game's own)" % base)
        self.new_name.set("")
        self.base_pick.set("")

    def remove_player(self):
        sel = self.plist.curselection()
        if sel:
            self.plist.delete(sel[0])
            del self.entries[sel[0]]

    def pick(self, v, sw):
        from tkinter import colorchooser
        c = colorchooser.askcolor(v.get(), parent=self)[1]
        if c:
            v.set(c.upper())
            sw.config(bg=c)

    def pick_logo(self):
        from tkinter import filedialog
        pth = filedialog.askopenfilename(parent=self, filetypes=[("Pictures", "*.png *.jpg *.jpeg *.webp"),
                                                                 ("All files", "*.*")])
        if pth:
            self.logo.set(pth)

    def create(self):
        from tkinter import filedialog
        import teampack
        city, name = self.vars["City"].get().strip(), self.vars["Name"].get().strip()
        short = self.vars["Short (scoreboard, jersey)"].get().strip() or name[:3].upper()
        parent = filedialog.askdirectory(parent=self, title="Make the team folder in...")
        if not parent:
            return
        out = os.path.join(parent, teampack.slug("%s %s" % (city, name)))
        if os.path.exists(out) and os.listdir(out) and not messagebox.askyesno(
                "New team", "%s already exists. Write over it?" % out, parent=self):
            return
        players = list(self.entries)
        if len(players) < 2:
            messagebox.showinfo("New team", "Add at least 2 players (matches are 2 on 2).", parent=self)
            return
        args = (out, city, name, short, self.colours["Main colour"].get(), self.colours["Second colour"].get(),
                players, self.logo.get().strip() or None)

        def done(problems):
            if problems:
                messagebox.showwarning("New team", "Not found (left out):\n" + "\n".join(problems), parent=self)
            self.destroy()
            self.app.add_team_now(out)
        self.app._job(lambda say: teampack.new_team(*args, say=say), done, "Making the team...")


class ImportDialog(tk.Toplevel):
    """Where each pack goes (an empty slot, or a team it replaces), a check that shows exactly what
    would change - who leaves the game to make room - and then the import."""

    EMPTY = "An empty slot"

    def __init__(self, app, packs):
        super().__init__(app)
        self.app, self.packs, self.game = app, packs, None
        self.title("Import teams")
        self.transient(app)
        r = app.roster
        teams = [r.teams[k] for k in sorted(r.teams) if k != 99]
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Where should each team go?", font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        self.targets = []
        for i, pk in enumerate(packs):
            ttk.Label(f, text="%s  (%d players)" % (pk.title, len(pk.players))).grid(
                row=i + 1, column=0, sticky="w", pady=2)
            cb = ttk.Combobox(f, state="readonly", width=40, values=[self.EMPTY] + ["Replace " + t for t in teams])
            cb.set(self.EMPTY)
            cb.grid(row=i + 1, column=1, sticky="w", padx=8)
            cb.bind("<<ComboboxSelected>>", lambda e: self.invalidate())
            self.targets.append(cb)
        n = len(packs) + 1
        self.auto = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Make room when needed: Roswell aliens first, then JAMbots, hidden players, mascots "
                        "(they leave the game)", variable=self.auto, command=self.invalidate).grid(
            row=n, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.out = tk.Text(f, width=100, height=16, wrap="word")
        self.out.grid(row=n + 1, column=0, columnspan=2, pady=8, sticky="nsew")
        b = ttk.Frame(f)
        b.grid(row=n + 2, column=0, columnspan=2, sticky="e")
        ttk.Button(b, text="Check", command=self.check).pack(side="left")
        self.go = ttk.Button(b, text="Import", command=self.do_import, state="disabled")
        self.go.pack(side="left", padx=6)
        ttk.Button(b, text="Close", command=self.destroy).pack(side="left")
        self.write("Pick where each team goes, then Check: nothing is written until Import.\n")

    def write(self, text):
        self.out.insert("end", text)
        self.out.see("end")

    def invalidate(self):
        self.game = None
        self.go.config(state="disabled")

    def choices(self):
        out = []
        for cb in self.targets:
            v = cb.get()
            out.append(None if v == self.EMPTY else int(v.split()[1]))
        return out

    def check(self):
        import threading
        import teampack
        self.invalidate()
        self.out.delete("1.0", "end")
        choice, auto, root = self.choices(), self.auto.get(), self.app.game_root()
        lines = []

        def work():
            g = teampack.Game(root, say=lines.append)
            empty = [t for t in g.empty_teams() if t not in choice]
            for pk, tid in zip(self.packs, choice):
                if tid is None:
                    if not empty:
                        raise RuntimeError("No empty team slot left for %s: choose a team for it to replace." % pk.title)
                    tid = empty.pop(0)
                self.app.after(0, lambda t=pk.title: self.app.status.config(text="Checking %s ..." % t))
                g.put(pk, tid, g.plan(pk, tid, auto=auto))
            return g

        def done(g):
            self.game = g
            self.write("\n".join(lines) + "\n\nNothing written yet: Import to apply this.\n")
            self.go.config(state="normal")
            self.app.status.config(text="Checked %d team(s)." % len(self.packs))

        def fail(ex):
            self.write("\n".join(lines) + "\n%s\n" % ex)
            if isinstance(ex, teampack.NeedRoom):
                self.write("Tick \"Make room when needed\" (or pick a bigger team to replace) and Check again.\n")
            self.app.status.config(text="Check failed.")

        def run():
            try:
                g = work()
                self.app.after(0, lambda: done(g))
            except Exception as ex:
                self.app.after(0, lambda ex=ex: fail(ex))
        self.write("Checking (this reads the game's files: a few seconds)...\n")
        threading.Thread(target=run, daemon=True).start()

    def do_import(self):
        import threading
        g = self.game
        if g is None:
            return
        self.go.config(state="disabled")
        self.write("\nWriting...\n")

        def finish():
            self.write("Done. The game shows them from its next start.\n")
            self.app.model = self.app.roster = self.app.ruleset = self.app.ant = None
            self.app.load()
            self.app.status.config(text="Imported %d team(s)." % len(self.packs))

        def run():
            try:
                g.save()
                self.app.after(0, finish)
            except Exception as ex:
                self.app.after(0, lambda ex=ex: messagebox.showerror("Import teams", str(ex), parent=self))
        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
