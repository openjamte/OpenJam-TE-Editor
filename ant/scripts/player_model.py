"""Player models from ge_player_big.ast (EA RSF), skinned to the animation rig.

Each part is a pair of archive entries:

- <PART>_GEO: chunk GEOM > VFMT (text vertex format, e.g. "p0:00:00:0001:4f16 n0:08:...:4f16
  t0:10:...:2f16" = position, normal, uv as half floats at byte offsets 0, 8, 16), STRM
  (+9 vertex count, +13 stride, data at +21), INDX (+9 index count) > ID16 (16-bit indices,
  data right after the tag), MESH > TLST (triangle list).
- <PART>_MESH: chunk WEIT (+28 influences per vertex, +32 vertex count... weights as floats
  from +32, then one bone index byte per influence) and SKTN (+16 bone count, then per bone
  u32 length + name + NUL, then one 4x4 float matrix per bone: the inverse bind pose,
  row-vector convention, so transposed it maps rest-pose world space to bone space).

All big-endian. The bones are joints of Bounce_ANT_Skeleton_Rig by name, and the inverse bind
matrices match the rig's rest pose (DefaultVector3/4Values) to ~0.001 - no retargeting.
"""
import os
import re
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "editor"))
import bgfa  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "..", ".."))
import paths  # noqa: E402


def default_archive():
    """The game's player models: the stock copy if the editor has kept one."""
    f = os.path.join(paths.GAME_ROOT, "data", "xenon", "bigs", "ge_player_big.ast")
    return f + ".original" if os.path.exists(f + ".original") else f


class Parts:
    def __init__(self, path=None):
        self.a = bgfa.Archive(path or default_archive())
        self.by = {e["name"]: e for e in self.a.entries}

    def raw(self, name):
        return self.a.read(self.by[name])

    def names(self):
        return sorted(self.by)

    def part(self, name):
        """name without suffix, e.g. AVERAGE_BODY -> dict of arrays."""
        geo = read_geo(self.raw(name + "_GEO"))
        mesh_name = name + "_MESH"
        if mesh_name in self.by:
            geo.update(read_mesh(self.raw(mesh_name)))
        return geo


def _tag(d, tag, start=0):
    i = d.find(tag, start)
    if i < 0:
        raise ValueError("no %s chunk" % tag.decode())
    return i


def read_geo(d):
    i = _tag(d, b"VFMT")
    n = struct.unpack_from(">I", d, i + 4)[0]
    fmt = d[i + 8:i + 8 + n].decode(errors="replace").strip("\0")
    comps = {}
    for item in fmt.split():
        m = re.match(r"([a-z])\d:([0-9a-f]{2}):", item)
        if m:
            comps[m.group(1)] = (int(m.group(2), 16), item.split(":")[-1])
    s = _tag(d, b"STRM", i)
    count, stride = struct.unpack_from(">II", d, s + 9)
    raw = np.frombuffer(d, dtype=np.uint8, count=count * stride, offset=s + 21).reshape(count, stride)

    def comp(key, n_out):
        off, typ = comps[key]
        n_in = int(typ[0])
        assert typ[1:] == "f16", typ
        v = raw[:, off:off + 2 * n_in].copy().view(">f2").astype(np.float32)
        return v[:, :n_out]
    out = {"format": fmt, "pos": comp("p", 3), "normal": comp("n", 3) if "n" in comps else None,
           "uv": comp("t", 2) if "t" in comps else None}
    x = _tag(d, b"INDX", s)
    nidx = struct.unpack_from(">I", d, x + 9)[0]
    t = _tag(d, b"ID16", x)
    idx = np.frombuffer(d, dtype=">u2", count=nidx, offset=t + 4).astype(np.int32)
    out["tris"] = idx.reshape(-1, 3)
    assert out["tris"].max() < count
    return out


def read_mesh(d):
    w = _tag(d, b"WEIT")
    infl, count = struct.unpack_from(">II", d, w + 24)
    weights = np.frombuffer(d, dtype=">f4", count=count * infl, offset=w + 32).reshape(count, infl).astype(np.float32)
    bidx = np.frombuffer(d, dtype=np.uint8, count=count * infl, offset=w + 32 + count * infl * 4).reshape(count, infl)
    s = _tag(d, b"SKTN", w)
    nb = struct.unpack_from(">I", d, s + 16)[0]
    q = s + 20
    bones = []
    for _ in range(nb):
        ln = struct.unpack_from(">I", d, q)[0]
        bones.append(d[q + 4:q + 4 + ln].decode())
        q += 4 + ln + 1
    inv = np.frombuffer(d, dtype=">f4", count=nb * 16, offset=q).reshape(nb, 4, 4).astype(np.float64)
    inv = np.transpose(inv, (0, 2, 1))          # row-vector -> column-vector convention
    return {"weights": weights, "bone_index": bidx, "bones": bones, "inv_bind": inv}


def qmat(q):
    x, y, z, w = q
    n = (x * x + y * y + z * z + w * w) ** 0.5 or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def world_matrices(joints, t_def, q_def, rot_names, vec_names, qs=None, vs=None):
    """4x4 world matrix per rig joint for a pose (quaternions per rotation slot, vectors per
    vector slot, as anim_to_bvh.merge gives them); None = the rest pose."""
    rq = {n[:-2]: k for k, n in enumerate(rot_names) if n.endswith(".q")}
    vt = {n[:-2]: k for k, n in enumerate(vec_names) if n.endswith(".t")}
    world = []
    for name, parent in joints:
        name = name or ""
        q = qs[rq[name]] if qs is not None and name in rq else q_def.get(name + ".q", (0, 0, 0, 1))
        t = vs[vt[name]] if vs is not None and name in vt else t_def.get(name + ".t", (0, 0, 0))
        m = np.eye(4)
        m[:3, :3] = qmat(q)
        m[:3, 3] = t[:3]
        world.append(m if parent < 0 else world[parent] @ m)
    return world


def skin(part, joints, world):
    """Posed vertex positions (and normals) for a part, given rig joint world matrices."""
    idx = {n: i for i, (n, _p) in enumerate(joints)}
    mats = np.stack([world[idx[b]] @ part["inv_bind"][k] for k, b in enumerate(part["bones"])])  # (B,4,4)
    p = np.c_[part["pos"], np.ones(len(part["pos"]))]
    out = np.zeros((len(p), 3))
    nrm = np.zeros((len(p), 3)) if part.get("normal") is not None else None
    for k in range(part["weights"].shape[1]):
        m = mats[part["bone_index"][:, k]]                       # (V,4,4)
        w = part["weights"][:, k:k + 1]
        out += w * np.einsum("vij,vj->vi", m, p)[:, :3]
        if nrm is not None:
            nrm += w * np.einsum("vij,vj->vi", m[:, :3, :3], part["normal"])
    if nrm is not None:
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
    return out, nrm
