import struct, os
import os as _os, sys  # noqa: E402
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import paths  # noqa: E402,F401  (puts OpenJam's tools folder on sys.path)
F = paths.ant_source()
def load():
    with open(F,'rb') as f: return f.read()
def u32(d,o): return struct.unpack_from('>I',d,o)[0]
def u16(d,o): return struct.unpack_from('>H',d,o)[0]
def f32(d,o): return struct.unpack_from('>f',d,o)[0]
