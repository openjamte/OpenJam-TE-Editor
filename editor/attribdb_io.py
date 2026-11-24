"""Unpack and repack attribdb_big.ast, keeping its RefPack compression.

    python attribdb_io.py unpack IN.ast OUTDIR
    python attribdb_io.py pack   ORIGINAL.ast INDIR OUT.ast

pack takes the original archive as the template (header, entry order, names)
and replaces each entry's payload with INDIR/<entry name>, RefPack-compressed.
"""
import os
import sys

import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ast_repack import Archive  # noqa: E402
import refpack  # noqa: E402
import refpack_compress  # noqa: E402


def read_entry(a, e):
    blob = a.raw[e["offset"]:e["offset"] + e["zsize"]]
    if blob[1:2] == b"\xfb":
        return refpack.decompress(blob)
    return a.read(e)


def unpack(src, outdir):
    a = Archive(src)
    os.makedirs(outdir, exist_ok=True)
    for e in a.entries:
        data = read_entry(a, e)
        with open(os.path.join(outdir, e["name"]), "wb") as f:
            f.write(data)
        print("  %-14s %8d -> %8d" % (e["name"], e["zsize"], len(data)))


def pack(template, indir, dst):
    a = Archive(template)
    align = 1 << a.offset_shift
    order = sorted(range(a.files), key=lambda i: a.entries[i]["offset"])
    start = min(e["offset"] for e in a.entries)
    out = bytearray(a.raw[:start])
    placed = {}
    for i in order:
        e = a.entries[i]
        data = open(os.path.join(indir, e["name"]), "rb").read()
        z = refpack_compress.compress(data)
        if refpack.decompress(z) != data:
            raise RuntimeError("RefPack round trip failed for " + e["name"])
        if len(out) % align:
            out += b"\0" * (align - len(out) % align)
        placed[i] = (len(out), len(z), len(data))
        out += z
        print("  %-14s %8d -> %8d (was %d)" % (e["name"], len(data), len(z), e["zsize"]))
    for i in range(a.files):
        e = a.entries[i]
        off, zsize, usize = placed[i]
        rec = bytearray(e["head"])
        rec += a._put(off >> a.offset_shift, a.offset_bytes)
        rec += a._put(zsize, a.zsize_bytes)
        rec += a._put(usize - zsize, a.size_bytes)  # stored as growth on unpack
        rec += e["name_bytes"]
        assert len(rec) == a.rec
        p = a.table_off + i * a.rec
        out[p:p + a.rec] = rec
    with open(dst, "wb") as f:
        f.write(bytes(out))
    # verify by reading it back
    b = Archive(dst)
    for e in b.entries:
        if read_entry(b, e) != open(os.path.join(indir, e["name"]), "rb").read():
            raise RuntimeError("verification failed for " + e["name"])
    print("wrote", dst, len(out), "bytes (verified)")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "unpack":
        unpack(sys.argv[2], sys.argv[3])
    elif cmd == "pack":
        pack(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        raise SystemExit(__doc__)
