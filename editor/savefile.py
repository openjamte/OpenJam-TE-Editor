"""NBA JAM: On Fire Edition PROGRESS save (Xbox 360 layout, as OpenJam writes it).

    +0x00  char[16] "TXT_SAVELOAD_PR"
    +0x10  u32      CRC-32 (zlib/standard) of everything from +0x1C to the end
    +0x14  8 bytes  zero
    +0x1C  u32      ?
    +0x20  u32      size of the embedded database
    +0x24  ...      TDB database (playerunlocks, storeitems, userprofile, ...)
    then   u32      ~CRC-32/MSB-first of the database, then further data kept as is
"""
import os
import shutil
import struct
import time
import zlib

import tdb


class ProgressSave:
    def __init__(self, path, meta):
        self.path = path
        self.raw = bytearray(open(path, "rb").read())
        if not self.raw.startswith(b"TXT_SAVELOAD_PR"):
            raise ValueError("not a PROGRESS save")
        if zlib.crc32(self.raw[0x1C:]) != struct.unpack_from(">I", self.raw, 0x10)[0]:
            raise ValueError("save checksum does not match; refusing to edit")
        n = struct.unpack_from(">I", self.raw, 0x20)[0]
        self.n = n
        self.db = tdb.DB(path, meta, data=self.raw[0x24:0x24 + n])
        if self.db.check():
            raise ValueError("embedded database checksums do not match")
        self.orig = bytes(self.db.data)

    def dirty(self):
        return bytes(self.db.data) != self.orig

    def build(self):
        self.db.fix_crcs()
        assert len(self.db.data) == self.n
        out = bytearray(self.raw)
        out[0x24:0x24 + self.n] = self.db.data
        struct.pack_into(">I", out, 0x24 + self.n, tdb.crc(self.db.data) ^ 0xFFFFFFFF)
        struct.pack_into(">I", out, 0x10, zlib.crc32(out[0x1C:]))
        return bytes(out)

    def save(self, backup_dir):
        os.makedirs(backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(self.path, os.path.join(backup_dir, os.path.basename(self.path) + "." + stamp + ".bak"))
        data = self.build()
        check = ProgressSave.__new__(ProgressSave)
        tmp = self.path + ".new"
        with open(tmp, "wb") as f:
            f.write(data)
        ProgressSave.__init__(check, tmp, None)  # verifies both checksum layers
        os.replace(tmp, self.path)
        self.raw = bytearray(data)
        self.orig = bytes(self.db.data)

    # convenience edits -------------------------------------------------
    def unlock_all_players(self):
        t = self.db.tables["playerunlocks"]
        n = 0
        for r in t.rows():
            if not t.get(r, "Unlocked"):
                t.set(r, "Unlocked", 1)
                n += 1
        return n

    def unlock_all_teams(self, include_invalid=False):
        """Bonus teams (mascots, SSX, Beastie Boys, ...) are locked per save. Teams EA left
        marked INVALID look like cut placeholders and are skipped unless asked for."""
        t = self.db.tables["team"]
        n = 0
        for r in t.rows():
            name = "%s %s" % (t.get(r, "City"), t.get(r, "Name"))
            if not include_invalid and "INVALID" in name.upper():
                continue
            if not t.get(r, "Unlocked"):
                t.set(r, "Unlocked", 1)
                n += 1
        return n

    def complete_challenges(self):
        """Mark every challenge/achievement done. Privileges (big head, unlimited turbo,
        filters, balls...) and boss battles are rewards for these."""
        t = self.db.tables["achievement"]
        n = 0
        for r in t.rows():
            if not t.get(r, "Achieved"):
                t.set(r, "Achieved", 1)
                n += 1
        return n

    def unlock_store(self, purchase=False):
        t = self.db.tables["storeitems"]
        n = 0
        for r in t.rows():
            if not t.get(r, "Unlocked") or (purchase and not t.get(r, "Purchased")):
                n += 1
            t.set(r, "Unlocked", 1)
            if purchase:
                t.set(r, "Purchased", 1)
        return n


def find_saves(game_root, mod_id="base"):
    out = []
    for dp, _dn, fns in os.walk(os.path.join(game_root, "saves", mod_id)):
        for fn in fns:
            if fn.startswith("PROGRESS") and not fn.endswith((".header", ".new", ".bak")):
                out.append(os.path.join(dp, fn))
    return sorted(out)
