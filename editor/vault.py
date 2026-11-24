"""Read-only parser for the modern, big-endian, 32-bit AttribSys vault in NBA JAM (ATTRIBDB_VLT + ATTRIBDB_BIN).

usage: vault.py DATADIR [extra_names.txt ...]
"""
import os
import re
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vlthash import hash32

T_DB = hash32("Attrib::DatabaseLoadData")
T_CLASS = hash32("Attrib::ClassLoadData")
T_COLL = hash32("Attrib::CollectionLoadData")


def chunks(d):
    p, out = 0, {}
    while p + 8 <= len(d):
        tag, n = d[p:p + 4], struct.unpack(">I", d[p + 4:p + 8])[0]
        if n < 8 or not tag.isalpha():
            out["_rest"] = (p, len(d) - p)
            break
        out[tag.decode()] = (p, n)
        p += n
    return out


def load(datadir):
    vlt = open(os.path.join(datadir, "ATTRIBDB_VLT"), "rb").read()
    bin_ = open(os.path.join(datadir, "ATTRIBDB_BIN"), "rb").read()
    c = chunks(vlt)
    p, n = c["ExpN"]
    e = vlt[p + 8:p + n]
    cnt = struct.unpack(">I", e[:4])[0]
    exports = [struct.unpack(">IIII", e[4 + i * 16:20 + i * 16]) for i in range(cnt)]
    return vlt, bin_, c, exports


def strings_in(blob, minlen=3):
    return {m.decode("latin-1") for m in re.findall(rb"[\x20-\x7e]{%d,}" % minlen, blob)}


def build_dict(sources):
    names = set()
    for s in sources:
        names |= s
    # also each underscore/colon/dot separated piece, and lower-case variants
    extra = set()
    for s in names:
        extra.add(s.lower())
        for part in re.split(r"[^A-Za-z0-9_]", s):
            if part:
                extra.add(part)
    names |= extra
    return {hash32(s): s for s in names}


def main():
    datadir = sys.argv[1]
    vlt, bin_, c, exports = load(datadir)
    srcs = [strings_in(bin_), strings_in(vlt)]
    for f in sys.argv[2:]:
        srcs.append({l.strip() for l in open(f, encoding="latin-1") if l.strip()})
    d = build_dict(srcs)
    types = Counter(t for _, t, _, _ in exports)
    print("exports:", len(exports))
    for t, k in types.most_common():
        print(f"  {k:6}  {d.get(t, hex(t))}")
    ids = [i for i, t, _, _ in exports]
    hit = sum(1 for i in ids if i in d)
    print(f"export names resolved: {hit}/{len(ids)} ({100*hit/len(ids):.1f}%)")
    classes = [(i, s, o) for i, t, s, o in exports if t == T_CLASS]
    print("classes:", len(classes))
    for i, s, o in classes[:60]:
        print(f"  {i:08x}  {d.get(i, '?')}")


if __name__ == "__main__":
    main()
