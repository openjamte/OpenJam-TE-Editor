"""Edit layout fields of ATTRIBDB collections in place.

    python edit.py INDIR OUTDIR NAMES.txt  COLLECTION.FIELD=VALUE  [...]

INDIR holds ATTRIBDB_VLT/ATTRIBDB_BIN (unpacked); edited copies go to OUTDIR.
VALUE is a collection name for RefSpec fields (must exist in the class the
field currently points to), or a number for Int32/Float fields.

Only fixed-size layout values are changed, so nothing in the vault moves and
no pointers need fixing.

Example:
    python edit.py data/ofe360 work/edit names.txt lebron_james.HeadScale=1.3 \
        lebron_james.Shoes=generic_shoe_mesh
"""
import os
import shutil
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dump import Vault, TYPE  # noqa: E402
from vault import T_COLL  # noqa: E402
from vlthash import hash32  # noqa: E402

u32 = lambda b, o: struct.unpack_from(">I", b, o)[0]


def parse_key(s):
    return int(s[1:], 16) if s.startswith("#") else hash32(s)


def main():
    indir, outdir, names = sys.argv[1:4]
    edits = sys.argv[4:]
    v = Vault(indir, names)
    classes = v.classes()
    # collection key -> list of (vlt offset, class key)
    colls = {}
    by_class = {}
    for _k, t, _s, off in v.exports:
        if t == T_COLL:
            key, ck = struct.unpack_from(">II", v.vlt, off)
            colls.setdefault(key, []).append((off, ck))
            by_class.setdefault(ck, set()).add(key)
    data = bytearray(v.bin)
    for spec in edits:
        target, value = spec.split("=", 1)
        cname, fname = target.rsplit(".", 1)
        ckey, fkey = parse_key(cname), parse_key(fname)
        found = colls.get(ckey)
        if not found:
            raise SystemExit("no collection %r" % cname)
        found = [x for x in found if any(f["key"] == fkey for f in classes[x[1]]["fields"])] or found
        if len(found) > 1:
            raise SystemExit("%r exists in %d classes; use a more specific name" % (cname, len(found)))
        off, ck = found[0]
        field = next((f for f in classes[ck]["fields"] if f["key"] == fkey), None)
        if field is None:
            raise SystemExit("%s has no layout field %r (class %s)" % (cname, fname, v.n(ck)))
        lay = v.ptr.get(off + 0x1C)
        at = lay + field["offset"]
        t = TYPE.get(field["type"])
        old = v.value(field["type"], data, at, field["size"])
        if t == "RefSpec":
            cur_class = u32(data, at)
            vkey = parse_key(value)
            if vkey not in by_class.get(cur_class, ()):
                raise SystemExit("%r is not a collection of class %s" % (value, v.n(cur_class)))
            struct.pack_into(">I", data, at + 4, vkey)
        elif t == "Float":
            struct.pack_into(">f", data, at, float(value))
        elif t == "Int32":
            struct.pack_into(">i", data, at, int(value, 0))
        else:
            raise SystemExit("editing %s fields is not supported yet" % t)
        print("%s.%s: %s  ->  %s" % (cname, fname, old, v.value(field["type"], data, at, field["size"])))
    os.makedirs(outdir, exist_ok=True)
    shutil.copyfile(os.path.join(indir, "ATTRIBDB_VLT"), os.path.join(outdir, "ATTRIBDB_VLT"))
    with open(os.path.join(outdir, "ATTRIBDB_BIN"), "wb") as f:
        f.write(data)
    changed = sum(1 for a, b in zip(data, v.bin) if a != b)
    print("bytes changed:", changed)


if __name__ == "__main__":
    main()
