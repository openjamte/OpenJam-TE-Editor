"""Same-size edits to the ANT animation/gameplay file (data/xenon/anim/bounce.cba).

Built on the structure map in ant/out (made by ant/scripts/report.py
from the stock file). Every stock bounce.cba seen so far is byte-identical, and every
edit here keeps sizes, so those offsets hold; each reference is still checked before
it is changed.

  * dunk choosers: each entry has a Weight (f32) and, 0x4C after it, the 16-byte GUID
    of the dunk it plays
  * tuning: every numeric field of every asset (tuning.tsv), by file offset
"""
import collections
import os
import re
import shutil
import struct

import sys  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import paths  # noqa: E402
ANT_OUT = paths.ANT_OUT
REL = os.path.join("data", "xenon", "anim", "bounce.cba")
REF_AFTER_WEIGHT = 0x4C
KINDS = {"f32": ">f", "s32": ">i", "u32": ">I", "s16": ">h", "u16": ">H", "s8": ">b", "u8": ">B", "bool": ">B"}
SPEED_ASSETS = ["LocoTuner", "PlayerModuleData"]


class Entry:
    def __init__(self, weight_at, clip, kind):
        self.weight_at, self.ref_at, self.kind = weight_at, weight_at + REF_AFTER_WEIGHT, kind
        self.stock_clip = clip


class AntFile:
    def __init__(self, game_root):
        self.path = os.path.join(game_root, REL)
        self.data = bytearray(open(self.path, "rb").read())
        self.orig = bytes(self.data)
        self._load_assets()
        self._load_choosers()
        self._load_tuning()

    # -- maps -----------------------------------------------------------
    def _load_assets(self):
        rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(ANT_OUT, "assets.tsv"), encoding="utf-8")]
        h = rows[0]
        self.guid_of, self.name_of, self.type_of = {}, {}, {}
        for r in rows[1:]:
            if len(r) != len(h):
                continue
            name, typ, g = r[h.index("name")], r[h.index("type")], bytes.fromhex(r[h.index("guid")])
            self.guid_of.setdefault(name, g)
            self.name_of[g] = name
            self.type_of[name] = typ
        self.dunk_clips = sorted(n for n, t in self.type_of.items()
                                 if t == "InterceptControllerAsset" and n.startswith(("int_dunk_", "int_layup_", "int_alley_")))

    def _load_choosers(self):
        """{chooser label: [Entry]} and {package: [chooser label]} from dunk_packages.txt."""
        self.choosers = collections.OrderedDict()
        self.packages = collections.OrderedDict()
        chooser = package = None
        pending = None
        for line in open(os.path.join(ANT_OUT, "dunk_packages.txt"), encoding="utf-8"):
            m = re.match(r'PACKAGE \S+ "([^"]+)"', line)
            if m:
                package = m.group(1)
                self.packages.setdefault(package, [])
                continue
            m = re.search(r'ChooserControllerAsset "([^"]+)" @(0x[0-9a-f]+)', line)
            if m:
                chooser = "%s  @%s" % (m.group(1), m.group(2))
                if package and chooser not in self.packages[package]:
                    self.packages[package].append(chooser)
                new = chooser not in self.choosers
                self.choosers.setdefault(chooser, [])
                self._filling = new
                pending = None
                continue
            m = re.search(r"Weight=[-0-9.e]+\(@(0x[0-9a-f]+)\)", line)
            if m:
                pending = int(m.group(1), 16)
                continue
            m = re.search(r'(\w+Asset) "([^"]+)"', line)
            if m and pending is not None and chooser and getattr(self, "_filling", False):
                self.choosers[chooser].append(Entry(pending, m.group(2), m.group(1)))
            pending = None

    def _load_tuning(self):
        self.tuning = collections.OrderedDict()  # (type, asset, asset offset) -> [(field, kind, offset)]
        rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(ANT_OUT, "tuning.tsv"), encoding="utf-8")]
        h = rows[0]
        for r in rows[1:]:
            if len(r) != len(h) or r[h.index("kind")] not in KINDS:
                continue
            key = "%s  [%s]  @%s" % (r[h.index("asset")], r[h.index("type")], r[h.index("asset_offset")])
            self.tuning.setdefault(key, []).append((r[h.index("field")], r[h.index("kind")], int(r[h.index("file_offset")], 16)))

    # -- dunk entries ---------------------------------------------------------
    def weight(self, e):
        return struct.unpack_from(">f", self.data, e.weight_at)[0]

    def set_weight(self, e, w):
        struct.pack_into(">f", self.data, e.weight_at, float(w))

    def clip(self, e):
        return self.name_of.get(bytes(self.data[e.ref_at:e.ref_at + 16]), "?")

    def can_swap(self, e):
        return e.kind == "InterceptControllerAsset" and self.clip(e) in self.dunk_clips

    def set_clip(self, e, name):
        if not self.can_swap(e):
            raise ValueError("this entry is not a plain dunk clip and cannot be swapped")
        if name not in self.dunk_clips:
            raise ValueError("unknown dunk %r" % name)
        self.data[e.ref_at:e.ref_at + 16] = self.guid_of[name]

    # -- tuning -----------------------------------------------------------
    def value(self, kind, at):
        v = struct.unpack_from(KINDS[kind], self.data, at)[0]
        return ("%g" % v) if kind == "f32" else str(v)

    def set_value(self, kind, at, text):
        v = float(text) if kind == "f32" else int(float(text))
        struct.pack_into(KINDS[kind], self.data, at, v)

    # -- dunk clips: playback speed and height curve -----------------------
    def _load_clips(self):
        import json
        if hasattr(self, "clips"):
            return
        self.clips = json.load(open(os.path.join(ANT_OUT, "dunk_clips.json")))
        backup = self.path + ".original"
        self.stock = open(backup, "rb").read() if os.path.exists(backup) else bytes(self.orig)

    def clip_names(self):
        self._load_clips()
        return sorted(self.clips)

    def speed(self, clip):
        self._load_clips()
        offs = self.clips[clip]["fps"]
        return struct.unpack_from(">f", self.data, offs[0])[0] if offs else None

    def set_speed(self, clip, v):
        self._load_clips()
        for o in self.clips[clip]["fps"]:
            struct.pack_into(">f", self.data, o, float(v))

    def height(self, clip):
        """Current height curve as a multiple of the stock curve (1.0 = stock)."""
        self._load_clips()
        offs = self.clips[clip]["vcurve"]
        if not offs:
            return None
        cur = max(struct.unpack_from(">f", self.data, o)[0] for o in offs)
        stock = max(struct.unpack_from(">f", self.stock, o)[0] for o in offs)
        return cur / stock if stock else None

    def set_height(self, clip, factor):
        self._load_clips()
        for o in self.clips[clip]["vcurve"]:
            struct.pack_into(">f", self.data, o, struct.unpack_from(">f", self.stock, o)[0] * float(factor))

    def clip_scalars(self, clip):
        self._load_clips()
        return self.clips[clip]["scalars"]

    # -- everything: every numeric field of every asset (values.sqlite) ----
    def _db(self):
        import sqlite3
        if not hasattr(self, "_con"):
            self._con = sqlite3.connect(os.path.join(ANT_OUT, "values.sqlite"))
        return self._con

    def all_assets(self):
        """[(type, name, asset offset, number of values)]"""
        return self._db().execute("select type, asset, asset_off, n from assets order by type, asset").fetchall()

    def all_fields(self, asset_off, limit=400, like=""):
        con = self._db()
        total = con.execute("select count(*) from v where asset_off=?", (asset_off,)).fetchone()[0]
        rows = con.execute("select field, kind, off from v where asset_off=? and field like ? order by off limit ?",
                           (asset_off, "%" + like + "%", limit)).fetchall()
        return total, rows

    # -- file -------------------------------------------------------------
    def dirty(self):
        return bytes(self.data) != self.orig

    def save(self):
        backup = self.path + ".original"
        if not os.path.exists(backup):
            shutil.copy2(self.path, backup)
        tmp = self.path + ".new"
        with open(tmp, "wb") as f:
            f.write(self.data)
        if os.path.getsize(tmp) != len(self.orig):
            os.remove(tmp)
            raise RuntimeError("size changed; nothing written")
        os.replace(tmp, self.path)
        self.orig = bytes(self.data)

    def restore(self):
        backup = self.path + ".original"
        if os.path.exists(backup):
            shutil.copy2(backup, self.path)
