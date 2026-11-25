"""Unpack every entry of a BGFA .ast archive (zlib or RefPack). usage: unpack_ast.py IN.ast OUTDIR"""
import os, sys
import os as _os  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', 'editor'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bgfa import Archive
import refpack
a = Archive(sys.argv[1]); os.makedirs(sys.argv[2], exist_ok=True)
for e in a.entries:
    blob = a.raw[e["offset"]:e["offset"] + e["zsize"]]
    b = refpack.decompress(blob) if blob[1:2] == b"\xfb" else a.read(e)
    assert len(b) == e["usize"], (len(b), e["usize"])
    open(os.path.join(sys.argv[2], e["name"]), "wb").write(b)
    print(f"  {e['name']:14} {e['zsize']:>8} -> {len(b):>8}")
