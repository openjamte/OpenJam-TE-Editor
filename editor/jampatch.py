"""Patches (.jampatch): just the changes, applied on top of a game or mod folder.

A patch is a zip holding manifest.json and blobs/. The manifest lists operations, recorded by
meaning wherever the file format is understood, so a patch also applies to a different game
or mod where that makes sense:

    attrib   ATTRIBDB values by (collection, class, field/attribute) hash: lebron_james.HeadScale
    tdb      bounce.db fields by table, row key (the table's key="True" fields) and field
    rules    gamemode XML: setting + attribute = value
    entry    one archive (.ast) entry: whole new payload (blob) or byte ranges (old -> new)
    bytes    byte ranges of any other same-size file (old bytes are checked before writing)
    append   bytes added at the end of a file (the classic announcer's calls after the stock bank)
    file     a whole file (blob): anything the above can't describe
    disable  rename a file to <name>.disabled (how the intro video is skipped)

Making one:
    edits(root)          what the editor changed in a game/mod folder (each changed file vs the
                         .original the editor kept next to it)
    from_mod(mod, base)  everything an installed mod changes compared with the stock base game

Applying one keeps .original backups exactly as the editor does, and every write goes to a new
file that then replaces the old one, so files hard-linked between the base game and mod folders
are never changed through the link.

CLI:
    jampatch.py export  ROOT OUT.jampatch [name]
    jampatch.py frommod MODROOT BASEROOT OUT.jampatch [name]
    jampatch.py apply   PATCH ROOT [--dry-run]
    jampatch.py info    PATCH
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import paths  # noqa: E402
import attribdb_io  # noqa: E402
import tdb  # noqa: E402
import xpr2  # noqa: E402
from bgfa import Archive  # noqa: E402
from dump import Vault, TYPE  # noqa: E402
from vault import T_COLL  # noqa: E402

FORMAT = "nbajam-ofe-patch"
VERSION = 1
EXT = ".jampatch"
ATTRIB_REL = os.path.join("data", "xenon", "bigs", "attribdb_big.ast")
RULES_DIR = os.path.join("data", "common", "gamemode")
SETTING = re.compile(r'<(Float|Integer)\s+([^>]*?)/>')
ATTR = re.compile(r'(\w+)="([^"]*)"')
IDENT = re.compile(r"name|attribkey|city|abbrev", re.I)
RANGE_GAP = 16          # merge changed runs closer than this
RANGE_LIMIT = 64 * 1024  # more changed bytes than this: store the whole thing
EXTRA_ROOT_FILES = ["rend_roster_update_big.ast"]  # mods keep this beside data\
u32 = lambda b, o: struct.unpack_from(">I", b, o)[0]


def norm(rel):
    return rel.replace("\\", "/")


def native(rel):
    return rel.replace("/", os.sep)


def sha1_file(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------- where the stock copy is
def stock_path(root, rel):
    """The unmodified version of root/rel: the editor's .original, a backed-up folder, or the file."""
    p = os.path.join(root, native(rel))
    if os.path.exists(p + ".original"):
        return p + ".original"
    parts = native(rel).split(os.sep)
    for i in range(len(parts) - 1, 0, -1):  # a whole folder backed up (the rules)
        d = os.path.join(root, *parts[:i]) + ".original"
        if os.path.isdir(d):
            q = os.path.join(d, *parts[i:])
            if os.path.exists(q):
                return q
    if os.path.exists(p):
        return p
    if os.path.exists(p + ".disabled"):
        return p + ".disabled"
    return None


def _walk(top):
    for dp, dns, fns in os.walk(top):
        dns[:] = [d for d in dns if not os.path.islink(os.path.join(dp, d))
                  and not _is_junction(os.path.join(dp, d))]
        for fn in fns:
            yield os.path.join(dp, fn)


def _is_junction(p):
    try:
        return bool(os.lstat(p).st_file_attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except (AttributeError, OSError):
        return False


def _same(a, b):
    try:
        if os.path.samefile(a, b):
            return True
    except OSError:
        pass
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 20), fb.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def _starts_with(path, prefix_path):
    """Whether the file at path begins with the whole of the file at prefix_path."""
    n = os.path.getsize(prefix_path)
    if os.path.getsize(path) < n:
        return False
    with open(path, "rb") as fa, open(prefix_path, "rb") as fb:
        while n > 0:
            x, y = fa.read(min(n, 1 << 20)), fb.read(min(n, 1 << 20))
            if x != y:
                return False
            n -= len(y)
    return True


def _tail(path, start):
    with open(path, "rb") as f:
        f.seek(start)
        return f.read()


# --------------------------------------------------------------------------- byte ranges
def ranges(old, new):
    """[(offset, old hex, new hex)] covering every difference, or None if too much differs."""
    if len(old) != len(new):
        return None
    out, total, i, n = [], 0, 0, len(old)
    while i < n:
        if old[i] == new[i]:
            i += 1
            continue
        j = i
        k = i
        while k < n and k - j < RANGE_GAP:
            if old[k] != new[k]:
                j = k
            k += 1
        end = j + 1
        out.append((i, old[i:end].hex(), new[i:end].hex()))
        total += end - i
        if total > RANGE_LIMIT:
            return None
        i = end
    return out


def apply_ranges(buf, rngs):
    """Returns the list of offsets whose old bytes did not match (nothing is written then)."""
    bad = [o for o, old, _new in rngs if bytes(buf[o:o + len(old) // 2]).hex() != old]
    if not bad:
        for o, _old, new in rngs:
            b = bytes.fromhex(new)
            buf[o:o + len(b)] = b
    return bad


def already(buf, rngs):
    """True if every range already holds its new bytes (the patch was applied before)."""
    return all(bytes(buf[o:o + len(new) // 2]).hex() == new for o, _old, new in rngs)


# ---------------------------------------------------------------------------- ATTRIBDB
def _vault(ast_path):
    d = tempfile.mkdtemp(prefix="jampatch_attrib_")
    a = Archive(ast_path)
    for e in a.entries:
        with open(os.path.join(d, e["name"]), "wb") as f:
            f.write(attribdb_io.read_entry(a, e))
    return d, Vault(d, paths.ATTRIB_NAMES)


def attrib_slots(v):
    """(collection key, class key, slot id) -> (buffer 'bin'/'vlt', offset, size, label).

    Slot ids: 'L<field key>' for layout fields, 'E<attribute key>' for a collection's own
    attributes. Text fields are skipped: they hold string-table offsets, not values.
    """
    classes = v.classes()
    out = {}
    for _k, t, _s, off in v.exports:
        if t != T_COLL:
            continue
        key, ck = struct.unpack_from(">II", v.vlt, off)
        cname = v.n(key)
        cls = classes.get(ck)
        lay = v.ptr.get(off + 0x1C)
        if cls and lay is not None:
            for f in cls["fields"]:
                tn = TYPE.get(f["type"])
                if tn == "Text":
                    continue
                size = f["size"] * max(1, f["count"])
                out[(key, ck, "L%08x" % f["key"])] = ("bin", lay + f["offset"], size,
                                                      "%s.%s" % (cname, v.n(f["key"])))
        nent = u32(v.vlt, off + 0x14)
        ntypes, typeslen = struct.unpack_from(">HH", v.vlt, off + 0x18)
        types = [u32(v.vlt, off + 0x20 + i * 4) for i in range(ntypes)]
        base = off + 0x20 + typeslen * 4
        for i in range(nent):
            ek, _d, etype, _fl = struct.unpack_from(">IIHH", v.vlt, base + i * 12)
            tn = TYPE.get(types[etype]) if etype < len(types) else None
            if tn == "Text":
                continue
            slot = base + i * 12 + 4
            label = "%s.%s" % (cname, v.n(ek))
            dest = v.ptr.get(slot)
            if dest is None:
                out[(key, ck, "E%08x" % ek)] = ("vlt", slot, 4, label)
                continue
            if dest + 8 > len(v.bin):
                continue
            count, cap, esize, _p = struct.unpack_from(">HHHH", v.bin, dest)
            if 0 < esize <= 64 and count <= 4096 and cap >= count:
                out[(key, ck, "E%08x" % ek)] = ("bin", dest, 8 + cap * esize, label)
            elif tn in Vault.SIZES:
                out[(key, ck, "E%08x" % ek)] = ("bin", dest, Vault.SIZES[tn], label)
    return out


def diff_attrib(old_path, new_path):
    """List of [coll, class, slot, new hex, label], or None if the files differ in structure."""
    d1, a = _vault(old_path)
    d2, b = _vault(new_path)
    try:
        sa, sb = attrib_slots(a), attrib_slots(b)
        if set(sa) != set(sb):
            return None
        out = []
        for k, (buf, off, size, label) in sb.items():
            ob, ooff, osize, _l = sa[k]
            if osize != size:
                return None
            x = (a.vlt if ob == "vlt" else a.bin)[ooff:ooff + size]
            y = (b.vlt if buf == "vlt" else b.bin)[off:off + size]
            if x != y:
                out.append(["%08x" % k[0], "%08x" % k[1], k[2], y.hex(), label])
        # only trust it if those values account for every changed byte
        def reproduces(sets):
            data = {"bin": bytearray(a.bin), "vlt": bytearray(a.vlt)}
            for coll, cls, slot, hexval, _l in sets:
                buf, off, size, _x = sa[(int(coll, 16), int(cls, 16), slot)]
                data[buf][off:off + size] = bytes.fromhex(hexval)
            return bytes(data["bin"]) == bytes(b.bin) and bytes(data["vlt"]) == bytes(b.vlt)
        if not reproduces(out):
            return None
        # big blocks (a collection's whole Items list) that only repeat the smaller values inside
        # them: left out, since another game's blocks rarely have the same size
        small = [r for r in out if len(r[3]) <= 2 * 4096]
        if len(small) < len(out) and reproduces(small):
            out = small
        return sorted(out, key=lambda r: r[4])
    finally:
        shutil.rmtree(d1, ignore_errors=True)
        shutil.rmtree(d2, ignore_errors=True)


def apply_attrib(path, sets, dry, report):
    d, v = _vault(path)
    try:
        slots = attrib_slots(v)
        data = {"bin": bytearray(v.bin), "vlt": bytearray(v.vlt)}
        done = 0
        for coll, cls, slot, hexval, label in sets:
            k = (int(coll, 16), int(cls, 16), slot)
            new = bytes.fromhex(hexval)
            if k not in slots:
                report.skip("%s: not in this game's ATTRIBDB" % label)
                continue
            buf, off, size, _l = slots[k]
            if size != len(new):
                report.skip("%s: different size here" % label)
                continue
            data[buf][off:off + size] = new
            done += 1
        report.ok("ATTRIBDB: %d value(s)" % done)
        if dry or not done:
            return
        with open(os.path.join(d, "ATTRIBDB_BIN"), "wb") as f:
            f.write(data["bin"])
        with open(os.path.join(d, "ATTRIBDB_VLT"), "wb") as f:
            f.write(data["vlt"])
        _backup(path)
        tmp = path + ".new"
        attribdb_io.pack(path, d, tmp)  # verifies by reading back
        os.replace(tmp, path)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# --------------------------------------------------------------------------- bounce.db
def _meta_keys(meta):
    """table short name -> ([key field short names], {short: long})."""
    import xml.etree.ElementTree as ET
    out = {}
    for te in ET.parse(meta).getroot().iter("table"):
        keys, names = [], {}
        for fe in te.iter("field"):
            names[fe.get("shortname")] = fe.get("name")
            if fe.get("key") == "True":
                keys.append(fe.get("shortname"))
        out[te.get("shortname")] = (keys, names, te.get("name"))
    return out


def diff_tdb(old_path, new_path, meta):
    a, b = tdb.DB(old_path), tdb.DB(new_path)
    if [(t.short, t.reclen, t.count, sorted(t.fields.items())) for t in a.order] != \
       [(t.short, t.reclen, t.count, sorted(t.fields.items())) for t in b.order]:
        return None
    keys = _meta_keys(meta) if meta and os.path.exists(meta) else {}
    out = []
    for ta, tb in zip(a.order, b.order):
        kf, names, tname = keys.get(ta.short, ([], {}, ta.short))
        kf = [k for k in kf if k in ta.fields]
        for r in range(ta.count):
            s = ta.recstart + r * ta.reclen
            if a.data[s:s + ta.reclen] == b.data[s:s + ta.reclen]:
                continue
            changed = {f: tb.get(r, f) for f in ta.fields if ta.get(r, f) != tb.get(r, f)}
            if not changed:
                continue
            key = {k: ta.get(r, k) for k in kf}
            # names that say which row this is, so a patch finds the same player/team in a mod
            ident = {f: ta.get(r, f) for f, (typ, _o, _b) in ta.fields.items()
                     if typ == 0 and f not in changed and IDENT.search(names.get(f, ""))
                     and ta.get(r, f)}
            who = " ".join(str(v) for v in ident.values())
            label = "%s row %d%s" % (tname, r, (" (%s)" % who) if who else "")
            out.append({"table": ta.short, "row": r, "key": key, "ident": ident, "set": changed,
                        "label": label, "names": {f: names.get(f, f) for f in changed}})
    # only trust it if those fields account for every changed byte (CRCs aside)
    c = tdb.DB(old_path)
    for item in out:
        t = c.tables[item["table"]]
        for f, v in item["set"].items():
            t.set(item["row"], f, v)
    c.fix_crcs()
    if bytes(c.data) != bytes(b.data):
        return None
    return out


def apply_tdb(path, rows, dry, report):
    db = tdb.DB(path)
    done = 0
    for item in rows:
        t = db.tables.get(item["table"])
        if t is None:
            report.skip("%s: no such table" % item["label"])
            continue
        def match(i, want):
            return all(k in t.fields and t.get(i, k) == v for k, v in want.items())
        ident = item.get("ident") or {}
        r = None
        if item["key"]:
            r = next((i for i in range(t.count) if match(i, item["key"])), None)
        elif item["row"] < t.count:
            r = item["row"]
        if r is not None and ident and not match(r, ident):
            r = None  # same ID, different player/team: look for it by name instead
        if r is None and ident:
            r = next((i for i in range(t.count) if match(i, ident)), None)
        if r is None:
            report.skip("%s: no matching row here" % item["label"])
            continue
        try:
            for f, val in item["set"].items():
                t.set(r, f, val)
            done += 1
        except (KeyError, ValueError) as ex:
            report.skip("%s: %s" % (item["label"], ex))
    report.ok("bounce.db: %d row(s)" % done)
    if dry or not done:
        return
    _backup(path)
    tmp = path + ".new"
    db.save(tmp)
    if tdb.DB(tmp).check():
        os.remove(tmp)
        raise RuntimeError("bounce.db CRC check failed; nothing was replaced")
    os.replace(tmp, path)


# ------------------------------------------------------------------------------- rules
def _settings(text):
    return {dict(ATTR.findall(m.group(2))).get("type"): dict(ATTR.findall(m.group(2)))
            for m in SETTING.finditer(text)}


def diff_rules(old_path, new_path):
    a = _settings(open(old_path, encoding="utf-8").read())
    b = _settings(open(new_path, encoding="utf-8").read())
    if set(a) != set(b):
        return None
    out = []
    for s, attrs in b.items():
        for k, v in attrs.items():
            if a[s].get(k) != v:
                out.append([s, k, v])
        if set(a[s]) - set(attrs):
            return None
    # only trust it if those settings account for every change in the file
    import rules
    text = open(old_path, "rb").read().decode("utf-8")
    for st, k, v in out:
        text = rules.set_in_text(text, st, k, v)
    if text.encode("utf-8") != open(new_path, "rb").read():
        return None
    return out


def apply_rules(root, rel, sets, dry, report):
    import rules
    rs = rules.Rules(root)
    fname = os.path.basename(native(rel))
    if fname not in rs.files:
        report.skip("%s: no such mode file here" % fname)
        return
    done = 0
    for s, k, v in sets:
        if s not in rs.settings(fname):
            report.skip("%s: no %s here" % (fname, s))
            continue
        rs.set(fname, s, k, v)
        done += 1
    report.ok("rules %s: %d change(s)" % (fname, done))
    if not dry and rs.dirty():
        rs.save()


# ---------------------------------------------------------------------------- archives
def _refpack(path):
    a = Archive(path)
    return any(a.raw[e["offset"] + 1:e["offset"] + 2] == b"\xfb" for e in a.entries[:4])


def _payload(a, e):
    return attribdb_io.read_entry(a, e)


def _pixels(b):
    if b[:4] == b"XPR2":
        try:
            return xpr2.to_dds(b)
        except Exception:
            return None
    return None


def diff_archive(old_path, new_path):
    """[(entry name, payload or ranges)] for changed entries, or None if entries were added/removed."""
    try:
        a, b = Archive(old_path), Archive(new_path)
    except ValueError:
        return None
    na, nb = [e["name"] for e in a.entries], [e["name"] for e in b.entries]
    if na == nb:  # same entries in the same order: match by position (names can repeat)
        pairs = list(zip(a.entries, b.entries))
    elif len(set(na)) == len(na) and sorted(na) == sorted(nb):
        ea = {e["name"]: e for e in a.entries}
        pairs = [(ea[e["name"]], e) for e in b.entries]
    else:
        return None
    out = []
    for ea_, e in pairs:
        x, y = _payload(a, ea_), _payload(b, e)
        if x == y:
            continue
        px = _pixels(x)
        if px is not None and px == _pixels(y):
            continue  # same picture, different encoding (e.g. a converted PS3 texture)
        out.append((e["name"], e["index"], ranges(x, y) or y))
    return out


def _occurrences(entries):
    """[(name, n)] where n counts earlier entries with the same name: a stable identity."""
    seen, out = {}, []
    for e in entries:
        n = seen.get(e["name"], 0)
        seen[e["name"]] = n + 1
        out.append((e["name"], n))
    return out


def plan_archive(old_path, new_path):
    """For an archive whose entries were added/removed/reordered: the new header + entry table,
    and per entry either 'stock' (take it from the target's own copy) or new data."""
    a, b = Archive(old_path), Archive(new_path)
    stock = dict(zip(_occurrences(a.entries), a.entries))
    start = min(e["offset"] for e in b.entries)
    plan = []
    for (name, n), e in zip(_occurrences(b.entries), b.entries):
        y = _payload(b, e)
        se = stock.get((name, n))
        if se is not None:
            x = _payload(a, se)
            if x == y or (_pixels(x) is not None and _pixels(x) == _pixels(y)):
                plan.append({"name": name, "n": n, "stock": True})
                continue
        plan.append({"name": name, "n": n, "data": y})
    return bytes(b.raw[:start]), plan


def build_archive(path, header, plan, read_blob, stock_path_):
    """Write path from a header/table blob and a plan; stock entries come from stock_path_."""
    tmpl = path + ".hdr"
    with open(tmpl, "wb") as f:
        f.write(header)
    try:
        b = Archive(tmpl)
        if len(b.entries) != len(plan):
            raise ValueError("archive plan does not match its header")
        a = Archive(stock_path_) if stock_path_ else None
        stock = dict(zip(_occurrences(a.entries), a.entries)) if a else {}
        payloads, missing = {}, []
        for i, item in enumerate(plan):
            if item.get("stock"):
                se = stock.get((item["name"], item["n"]))
                if se is None:
                    missing.append(item["name"])
                    continue
                payloads[i] = _payload(a, se)
            else:
                payloads[i] = read_blob(item["blob"])
        if missing:
            raise ValueError("%d entries this patch reuses are not in this game (e.g. %s)"
                             % (len(missing), missing[0]))
        tmp = path + ".new"
        b.write(tmp, payloads)
        c = Archive(tmp)
        for i, data in payloads.items():
            if c.read(c.entries[i]) != data:
                os.remove(tmp)
                raise RuntimeError("verification failed; nothing was replaced")
        return tmp
    finally:
        os.remove(tmpl)


# ------------------------------------------------------------------------------ report
class Report:
    def __init__(self, log=None):
        self.lines, self.skipped, self.log = [], [], log

    def ok(self, msg):
        self.lines.append(msg)
        if self.log:
            self.log(msg)

    def skip(self, msg):
        self.skipped.append(msg)

    def text(self):
        out = list(self.lines)
        if self.skipped:
            out.append("")
            out.append("Not applied (%d):" % len(self.skipped))
            out += ["  " + s for s in self.skipped[:200]]
            if len(self.skipped) > 200:
                out.append("  ... and %d more" % (len(self.skipped) - 200))
        return "\n".join(out)


def _backup(path):
    if os.path.exists(path) and not os.path.exists(path + ".original"):
        shutil.copy2(path, path + ".original")


# ---------------------------------------------------------------------------- building
class Builder:
    def __init__(self, out_path, info):
        self.out_path = out_path
        self.info = info
        self.ops = []
        self.base = {}
        self.tmp = out_path + ".partial"
        self.z = zipfile.ZipFile(self.tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6)
        self.nblob = 0

    def blob(self, data=None, path=None):
        name = "blobs/%05d.bin" % self.nblob
        self.nblob += 1
        if path:
            self.z.write(path, name)
        else:
            self.z.writestr(name, data)
        return name

    def add_file(self, rel, old, new, log):
        """Record how `new` (path) differs from `old` (stock path or None)."""
        rel = norm(rel)
        low = rel.lower()
        if old:
            self.base[rel] = sha1_file(old)
        if old is None:
            self.ops.append({"op": "file", "file": rel, "blob": self.blob(path=new)})
            return "new file"
        if low.endswith("attribdb_big.ast"):
            sets = diff_attrib(old, new)
            if sets is not None:
                self.ops.append({"op": "attrib", "file": rel, "set": sets})
                return "%d ATTRIBDB value(s)" % len(sets)
        elif low.endswith(".db") and open(new, "rb").read(2) == b"DB":
            meta = os.path.join(os.path.dirname(new), "bounce-meta.xml")
            rows = diff_tdb(old, new, meta)
            if rows is not None:
                self.ops.append({"op": "tdb", "file": rel, "rows": rows})
                return "%d database row(s)" % len(rows)
        elif low.startswith(norm(RULES_DIR).lower() + "/") and low.endswith(".xml"):
            sets = diff_rules(old, new)
            if sets is not None:
                self.ops.append({"op": "rules", "file": rel, "set": sets})
                return "%d rule change(s)" % len(sets)
        elif low.endswith(".ast") and open(new, "rb").read(4) == b"BGFA":
            entries = diff_archive(old, new)
            if entries is not None:
                for name, index, change in entries:
                    op = {"op": "entry", "file": rel, "entry": name, "index": index}
                    if isinstance(change, list):
                        op["ranges"] = change
                    else:
                        op["blob"] = self.blob(change)
                    self.ops.append(op)
                return "%d archive entr%s" % (len(entries), "y" if len(entries) == 1 else "ies")
            if not _refpack(new):
                header, plan = plan_archive(old, new)
                for item in plan:
                    if "data" in item:
                        item["blob"] = self.blob(item.pop("data"))
                self.ops.append({"op": "archive", "file": rel, "header": self.blob(header), "entries": plan})
                kept = sum(1 for i in plan if i.get("stock"))
                return "archive rebuilt: %d entries, %d from the stock game, %d new/changed" % (
                    len(plan), kept, len(plan) - kept)
        if os.path.getsize(old) == os.path.getsize(new) and os.path.getsize(new) < 64 << 20:
            r = ranges(open(old, "rb").read(), open(new, "rb").read())
            if r is not None:
                self.ops.append({"op": "bytes", "file": rel, "ranges": r})
                return "%d byte range(s)" % len(r)
        size = os.path.getsize(old)
        if os.path.getsize(new) > size and _starts_with(new, old):
            tail = _tail(new, size)
            self.ops.append({"op": "append", "file": rel, "size": size, "sha1": self.base[rel],
                             "blob": self.blob(tail)})
            return "%d KB added at the end" % (len(tail) // 1024)
        self.ops.append({"op": "file", "file": rel, "blob": self.blob(path=new)})
        return "whole file (%d KB)" % (os.path.getsize(new) // 1024)

    def disable(self, rel):
        self.ops.append({"op": "disable", "file": norm(rel)})

    def finish(self):
        manifest = dict(self.info, format=FORMAT, version=VERSION,
                        created=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                        base=self.base, ops=self.ops)
        self.z.writestr("manifest.json", json.dumps(manifest, indent=1))
        self.z.close()
        os.replace(self.tmp, self.out_path)
        return manifest

    def abort(self):
        self.z.close()
        if os.path.exists(self.tmp):
            os.remove(self.tmp)


def changed_files(root):
    """(rel, stock path, current path) for every file the editor changed under root/data,
    plus the rel paths it disabled."""
    data = os.path.join(root, "data")
    changed, disabled = [], []
    for p in _walk(data):
        rel = os.path.relpath(p, root)
        if p.endswith(".original") and os.path.isfile(p):
            cur = p[:-len(".original")]
            if os.path.exists(cur) and not _same(p, cur):
                changed.append((rel[:-len(".original")], p, cur))
        elif p.endswith(".disabled") and not os.path.exists(p[:-len(".disabled")]):
            disabled.append(rel[:-len(".disabled")])
    for dp, dns, _f in os.walk(data):  # folders backed up whole (rules)
        for d in dns:
            if d.endswith(".original"):
                bdir = os.path.join(dp, d)
                cdir = bdir[:-len(".original")]
                for q in _walk(bdir):
                    cur = os.path.join(cdir, os.path.relpath(q, bdir))
                    if os.path.exists(cur) and not _same(q, cur):
                        changed.append((os.path.relpath(cur, root), q, cur))
    return sorted(changed), sorted(disabled)


def export_edits(root, out_path, info, log=print):
    changed, disabled = changed_files(root)
    b = Builder(out_path, info)
    try:
        for rel, old, cur in changed:
            log("%s: %s" % (norm(rel), b.add_file(rel, old, cur, log)))
        for rel in disabled:
            b.disable(rel)
            log("%s: disabled" % norm(rel))
        if not b.ops:
            raise ValueError("Nothing has been changed in this game/mod yet (no saved edits found).")
        return b.finish()
    except BaseException:
        b.abort()
        raise


def from_mod(mod_root, base_root, out_path, info, log=print):
    """Everything an installed mod changes compared with the stock base game."""
    b = Builder(out_path, info)
    try:
        files = []
        for p in _walk(os.path.join(mod_root, "data")):
            if p.endswith((".original", ".new", ".partial")):
                continue
            files.append(os.path.relpath(p, mod_root))
        files += [f for f in EXTRA_ROOT_FILES if os.path.exists(os.path.join(mod_root, f))]
        n = 0
        for i, rel in enumerate(sorted(files)):
            cur = os.path.join(mod_root, rel)
            if rel.endswith(".disabled"):
                orig = rel[:-len(".disabled")]
                if not os.path.exists(os.path.join(mod_root, orig)) and stock_path(base_root, orig):
                    b.disable(orig)
                continue
            old = stock_path(base_root, rel)
            if old and old.endswith(".disabled"):
                old = old  # base disabled it; the mod has a real one
            if old and _same(old, cur):
                continue
            what = b.add_file(rel, old, cur, log)
            n += 1
            log("[%d/%d] %s: %s" % (i + 1, len(files), norm(rel), what))
        if not b.ops:
            raise ValueError("This mod doesn't change anything compared with the base game.")
        return b.finish()
    except BaseException:
        b.abort()
        raise


# ---------------------------------------------------------------------------- applying
def read_manifest(patch_path):
    with zipfile.ZipFile(patch_path) as z:
        m = json.loads(z.read("manifest.json"))
    if m.get("format") != FORMAT:
        raise ValueError("not an NBA JAM: On Fire Edition patch")
    if m.get("version", 0) > VERSION:
        raise ValueError("this patch needs a newer editor (format version %s)" % m.get("version"))
    return m


def summary(m):
    kinds = {}
    for op in m["ops"]:
        kinds[op["op"]] = kinds.get(op["op"], 0) + 1
    files = len({op["file"] for op in m["ops"]})
    lines = ["%s%s" % (m.get("name") or "(unnamed patch)", (" v" + m["mod_version"]) if m.get("mod_version") else ""),
             "by %s" % m["author"] if m.get("author") else "",
             m.get("description", ""),
             "%d change(s) to %d file(s): %s" % (len(m["ops"]), files,
                                                  ", ".join("%d %s" % (n, k) for k, n in sorted(kinds.items())))]
    return "\n".join(l for l in lines if l)


def apply_patch(patch_path, root, dry=False, log=None):
    m = read_manifest(patch_path)
    rep = Report(log)
    z = zipfile.ZipFile(patch_path)
    try:
        differ = [rel for rel, want in m.get("base", {}).items()
                  if (lambda sp: sp and not sp.endswith(".disabled") and os.path.getsize(sp) < 256 << 20
                      and sha1_file(sp) != want)(stock_path(root, rel))]
        if differ:
            rep.ok("note: %d file(s) here differ from the ones the patch was made from (expected when "
                   "applying to a mod); changes are matched by name, e.g. %s" % (len(differ), differ[0]))
        groups = {}
        for op in m["ops"]:
            groups.setdefault(op["file"], []).append(op)
        for rel, ops in groups.items():
            path = os.path.join(root, native(rel))
            if not os.path.abspath(path).startswith(os.path.abspath(root) + os.sep):
                rep.skip("%s: outside the game folder" % rel)
                continue
            kind = ops[0]["op"]
            if kind == "file":
                if not dry:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    _backup(path)
                    tmp = path + ".new"
                    with z.open(ops[0]["blob"]) as src, open(tmp, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                    os.replace(tmp, path)
                rep.ok("%s: replaced" % rel)
                continue
            if kind == "append":
                op = ops[0]
                tail = z.read(op["blob"])
                have = os.path.getsize(path) if os.path.exists(path) else -1
                if have == op["size"] + len(tail) and _tail(path, op["size"]) == tail:
                    rep.ok("%s: already applied" % rel)
                elif have != op["size"] or sha1_file(path) != op["sha1"]:
                    rep.skip("%s: not the file the patch adds to (it was changed some other way)" % rel)
                else:
                    if not dry:
                        _backup(path)
                        tmp = path + ".new"
                        with open(path, "rb") as src, open(tmp, "wb") as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
                            dst.write(tail)
                        os.replace(tmp, path)
                    rep.ok("%s: %d KB added" % (rel, len(tail) // 1024))
                continue
            if kind == "disable":
                if os.path.exists(path):
                    if not dry:
                        os.replace(path, path + ".disabled")
                    rep.ok("%s: disabled" % rel)
                continue
            if not os.path.exists(path):
                rep.skip("%s: missing here" % rel)
                continue
            if kind == "attrib":
                apply_attrib(path, ops[0]["set"], dry, rep)
            elif kind == "tdb":
                apply_tdb(path, ops[0]["rows"], dry, rep)
            elif kind == "rules":
                apply_rules(root, rel, ops[0]["set"], dry, rep)
            elif kind == "bytes":
                buf = bytearray(open(path, "rb").read())
                if already(buf, ops[0]["ranges"]):
                    rep.ok("%s: already applied" % rel)
                    continue
                bad = apply_ranges(buf, ops[0]["ranges"])
                if bad:
                    rep.skip("%s: contents differ here (at 0x%x); not changed" % (rel, bad[0]))
                    continue
                if not dry:
                    _backup(path)
                    with open(path + ".new", "wb") as f:
                        f.write(buf)
                    os.replace(path + ".new", path)
                rep.ok("%s: %d byte range(s)" % (rel, len(ops[0]["ranges"])))
            elif kind == "entry":
                _apply_entries(path, rel, ops, z, dry, rep)
            elif kind == "archive":
                op = ops[0]
                kept = sum(1 for i in op["entries"] if i.get("stock"))
                if not dry:
                    tmp = build_archive(path, z.read(op["header"]), op["entries"], z.read,
                                        stock_path(root, rel))
                    _backup(path)
                    os.replace(tmp, path)
                rep.ok("%s: rebuilt (%d entries, %d reused from this game)" % (rel, len(op["entries"]), kept))
    finally:
        z.close()
    return rep


def _apply_entries(path, rel, ops, z, dry, rep):
    a = Archive(path)
    names = [e["name"] for e in a.entries]
    payloads = {}
    for op in ops:
        if names.count(op["entry"]) == 1:
            e = a.entries[names.index(op["entry"])]
        elif op.get("index") is not None and op["index"] < len(names) and names[op["index"]] == op["entry"]:
            e = a.entries[op["index"]]
        else:
            e = None
        if e is None:
            rep.skip("%s: no entry %s here" % (rel, op["entry"]))
            continue
        if "blob" in op:
            payloads[e["index"]] = z.read(op["blob"])
        else:
            buf = bytearray(_payload(a, e))
            if already(buf, op["ranges"]):
                rep.ok("%s: entry %s already applied" % (rel, op["entry"]))
                continue
            if apply_ranges(buf, op["ranges"]):
                rep.skip("%s: entry %s differs here; not changed" % (rel, op["entry"]))
                continue
            payloads[e["index"]] = bytes(buf)
    if not payloads:
        return
    rep.ok("%s: %d entr%s" % (rel, len(payloads), "y" if len(payloads) == 1 else "ies"))
    if dry:
        return
    if any(_payload(a, a.entries[i])[1:2] == b"\xfb" for i in payloads):
        raise ValueError("%s: RefPack archives are only patched through ATTRIBDB changes" % rel)
    _backup(path)
    tmp = path + ".new"
    a.write(tmp, payloads)
    b = Archive(tmp)  # read back every replaced entry
    for i, data in payloads.items():
        if b.read(b.entries[i]) != data:
            os.remove(tmp)
            raise RuntimeError("%s: verification failed; nothing was replaced" % rel)
    os.replace(tmp, path)


def main(argv):
    if len(argv) < 2:
        raise SystemExit(__doc__)
    cmd = argv[1]
    if cmd == "export":
        m = export_edits(argv[2], argv[3], {"name": argv[4] if len(argv) > 4 else ""})
        print(summary(m))
    elif cmd == "frommod":
        m = from_mod(argv[2], argv[3], argv[4], {"name": argv[5] if len(argv) > 5 else ""})
        print(summary(m))
    elif cmd == "apply":
        rep = apply_patch(argv[2], argv[3], dry="--dry-run" in argv)
        print(rep.text())
    elif cmd == "info":
        print(summary(read_manifest(argv[2])))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
