"""Turn clips exported from the running game (OpenJam build, NBAJAM_ANIM_EXPORT=1 or =all ->
anim_export.bin) into BVH files for Blender and other tools.

    python anim_to_bvh.py anim_export.bin OUT_DIR [--fps 30]

The game hands back each frame as the clip's *animated* channels: rotations (x y z w,
big-endian floats, 16 bytes each), then vectors (x y z + pad). Which rig slots those are, and
the values of the rest, come from the clip asset:

- slot order is the rig's LayoutHierarchyAsset "AnimRig" (minus the trajectory deltas):
  rotations, then vectors. Player rig: 66 + 5. Stanchion (hoop, net, ball) rig: 8 + 7.
- Data starts with the constant channels (one palette index per component: 4 per rotation,
  3 per vector), then ConstChanMapSize bytes of run lengths over the slots, alternating
  animated / constant and starting with animated.
- constant rotation component = 2 * palette[i] - 1; constant vector component =
  VectorConstMin + VectorConstDelta * palette[i].

Joints without a slot keep the rig's default rotation; bone offsets are the rig's default
translations ("<joint>.t"). Joints with a translation slot (Hips, hand aux, net segments, the
ball...) get position channels, which replace the offset.
"""
import argparse
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from antfile import AntFile  # noqa: E402

RIG = "Bounce_ANT_Skeleton_Rig"
RIGS = (RIG, "stanchion_rig")


def _layout_slots(af, index, h):
    """Slots of a LayoutHierarchyAsset; each named layout resolves to the copy nearest in the file."""
    by = {}
    for i, a in enumerate(af.assets):
        by.setdefault((a.tname, a.name), []).append((i, a))
    slots = []
    for la in h["LayoutAssets"]:
        m = re.match(r'(\w+) "(.*)"', la)
        cands = by.get((m.group(1), m.group(2)), [])
        if not cands:
            continue
        _j, lv = min(cands, key=lambda c: abs(c[0] - index))
        slots += [(s["Name"], s["Type"]) for s in af.decode(lv).get("Slots", [])]
    return slots


def rig_info(af, rig=RIG):
    by = {(a.tname, a.name): a for a in af.assets}
    skel = af.decode(by[("SkeletonAsset", rig)])
    joints = [(j["JointName"], j["ParentIndex"]) for j in skel["Joints"]]
    names = {n for n, _p in joints}
    r = af.decode(by[("RigAsset", rig)])
    t_def = {d["DofName"].split(".", 1)[-1]: d["Value"][:3] for d in r["DefaultVector3Values"]}
    q_def = {d["DofName"].split(".", 1)[-1]: d["Value"] for d in r["DefaultVector4Values"]}
    best = None
    for i, a in enumerate(af.assets):
        if a.tname != "LayoutHierarchyAsset" or a.name != "AnimRig":
            continue
        slots = _layout_slots(af, i, af.decode(a))
        rot = [n for n, t in slots if t == 13 and n != "deltaQ"]
        vec = [n for n, t in slots if t == 12 and n != "deltaT"]
        if rot and all(n.rsplit(".", 1)[0] in names for n in rot + vec):
            if best is None or len(rot) > len(best[0]):
                best = (rot, vec)
    rot, vec = best
    return joints, t_def, q_def, rot, vec


def load_rigs(af):
    """{rig name: rig_info} for the rigs clips are made for."""
    out = {}
    for name in RIGS:
        out[name] = rig_info(af, name)
    return out


def clip_layouts(af):
    """{AnimId: (name, layout)}; layout = (rig, anim_rot_slots, anim_vec_slots, {rot slot: q},
    {vec slot: v}), slots being indices into the rig's rotation / vector lists.

    A clip's channels are rotations then vectors; ChannelToDofIndices ((count, first DOF)
    byte pairs) names the rig DOF of each. A clip with every channel of its rig fixes the
    DOF -> slot order; clips with fewer (no ball, no ball scale) map through it."""
    raw = []
    for a in af.assets:
        if a.tname == "Vbr2AnimationAsset":
            d = af.decode(a)
            b = bytes.fromhex(d["<BaseClass>"]["ChannelToDofIndices"]["IndexData"])
            dofs = [x for i in range(0, len(b), 2) for x in range(b[i + 1], b[i + 1] + b[i])]
            raw.append((a, d, dofs))
    slot_of = {}
    for rig, (nr_all, nv_all) in {RIG: (66, 5), "stanchion_rig": (8, 7)}.items():
        ref = next(dofs for _a, d, dofs in raw
                   if d["Rotations"] + d["ConstRotations"] == nr_all and d["Vectors"] + d["ConstVectors"] == nv_all)
        slot_of[rig] = {dof: (("r", p) if p < nr_all else ("v", p - nr_all)) for p, dof in enumerate(ref)}
    out = {}
    for a, d, dofs in raw:
        name = a.name.replace(" Anim", "")
        nr, nv, nf = d["Rotations"], d["Vectors"], d["Floats"]
        cr, cv = d["ConstRotations"], d["ConstVectors"]
        total_r, total_v = nr + cr, nv + cv
        data = d["Data"]
        data = bytes.fromhex(data) if isinstance(data, str) else bytes(data)
        pal = d["ConstantPalette"]
        cbytes = cr * 4 + cv * 3 + d["ConstFloats"]
        runs = data[cbytes:cbytes + d["ConstChanMapSize"]] if (cr or cv) else bytes([nr + nv])
        anim, const, slot, is_anim = [], [], 0, True
        for n in runs:
            (anim if is_anim else const).extend(range(slot, slot + n))
            slot += n
            is_anim = not is_anim
        ar = [s for s in anim if s < total_r]
        av = [s - total_r for s in anim if s >= total_r]
        cq, cvv = {}, {}
        ri = 0
        vi = cr * 4
        for s in const:
            if s < total_r:
                q = [2 * pal[b] - 1 for b in data[ri:ri + 4]]
                n = math.sqrt(sum(x * x for x in q)) or 1.0
                cq[s] = tuple(x / n for x in q)
                ri += 4
            else:
                cvv[s - total_r] = tuple(d["VectorConstMin"] + d["VectorConstDelta"] * pal[b]
                                         for b in data[vi:vi + 3])
                vi += 3
        ok = (len(ar) == nr and len(av) == nv and len(cq) == cr and len(cvv) == cv and nf == 0
              and len(dofs) == total_r + total_v)
        rig = RIG if total_r + total_v > 20 else "stanchion_rig"
        layout = None
        if ok and all(x in slot_of[rig] for x in dofs):
            to = lambda kind, i: slot_of[rig][dofs[i if kind == "r" else total_r + i]][1]
            kinds_ok = all(slot_of[rig][dofs[i]][0] == ("r" if i < total_r else "v") for i in range(len(dofs)))
            if kinds_ok:
                layout = (rig, [to("r", s) for s in ar], [to("v", s) for s in av],
                          {to("r", s): q for s, q in cq.items()}, {to("v", s): v for s, v in cvv.items()})
        out[d["<BaseClass>"]["AnimId"]] = (name, layout)
    return out


def clips(path):
    d = open(path, "rb").read()
    p = 0
    while p + 8 <= len(d):
        magic, ptr = struct.unpack_from("<II", d, p)
        if magic != 0x50494C43:
            raise ValueError("bad record at %d" % p)
        hdr = d[p + 8:p + 40]
        keys, rot, vec, flo, fb = struct.unpack_from("<5I", d, p + 40)
        anim_id = struct.unpack_from(">I", hdr, 24)[0]
        frames = [d[p + 60 + k * fb:p + 60 + (k + 1) * fb] for k in range(keys)]
        yield anim_id, ptr, keys, rot, vec, frames
        p += 60 + keys * fb


def recorded(path):
    """anim_frames.bin (NBAJAM_ANIM_RECORD) -> {AnimId: (keys, rot, vec, {frame: bytes})}."""
    d = open(path, "rb").read()
    out, p = {}, 0
    while p + 32 <= len(d):
        magic, anim, frame, keys, rot, vec, flo, n = struct.unpack_from("<8I", d, p)
        if magic != 0x4D415246 or p + 32 + n > len(d):
            break
        out.setdefault(anim, (keys, rot, vec, {}))[3][frame] = d[p + 32:p + 32 + n]
        p += 32 + n
    return out


def quat_to_euler_zxy(q):
    """Quaternion (x, y, z, w) -> BVH 'Zrotation Xrotation Yrotation' degrees (R = Rz*Rx*Ry)."""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    m00 = 1 - 2 * (y * y + z * z); m01 = 2 * (x * y - z * w)
    m10 = 2 * (x * y + z * w); m11 = 1 - 2 * (x * x + z * z)
    m20 = 2 * (x * z - y * w); m21 = 2 * (y * z + x * w); m22 = 1 - 2 * (x * x + y * y)
    ex = math.asin(max(-1.0, min(1.0, m21)))
    if abs(m21) < 0.9999:
        ez = math.atan2(-m01, m11)
        ey = math.atan2(-m20, m22)
    else:
        ez = math.atan2(m10, m00)
        ey = 0.0
    return math.degrees(ez), math.degrees(ex), math.degrees(ey)


def slerp(a, b, t):
    dot = sum(x * y for x, y in zip(a, b))
    if dot < 0:
        b, dot = tuple(-x for x in b), -dot
    if dot > 0.9995:
        r = tuple(x + (y - x) * t for x, y in zip(a, b))
    else:
        th = math.acos(dot)
        sa, sb = math.sin((1 - t) * th) / math.sin(th), math.sin(t * th) / math.sin(th)
        r = tuple(sa * x + sb * y for x, y in zip(a, b))
    n = math.sqrt(sum(x * x for x in r)) or 1.0
    return tuple(x / n for x in r)


def merge(frames, layout, q_def, rot_names, vec_names, t_def=None, gaps=False):
    """Export frames -> [(quats per rig rotation slot, vectors per rig vector slot)], constants
    filled in. gaps=True (recorder files, which miss frames): frames that don't hold a
    rotation are interpolated from the nearest real ones. The game's quaternions are up to ~5%
    off unit length, so the test is loose; a complete export is taken as it is."""
    _rig, ar, av, cq, cv = layout
    total_r, total_v = len(rot_names), len(vec_names)
    nr = len(ar)

    def real(fr):
        q = [struct.unpack_from(">4f", fr, 16 * k) for k in range(nr)]
        if gaps and q and abs(sum(v * v for v in q[min(2, nr - 1)]) - 1) > 0.1:
            return None
        v = [struct.unpack_from(">4f", fr, 16 * nr + 16 * k)[:3] for k in range(len(av))]
        if gaps and not q and not any(any(x) for x in v) and av:
            return None
        return q, v
    got = [real(fr) for fr in frames]
    idx = [i for i, g in enumerate(got) if g]
    if not idx:
        return None, 0
    filled = []
    for i, g in enumerate(got):
        if not g:
            lo = max((j for j in idx if j < i), default=None)
            hi = min((j for j in idx if j > i), default=None)
            if lo is None or hi is None:
                g = got[lo if hi is None else hi]
            else:
                t = (i - lo) / (hi - lo)
                (qa, va), (qb, vb) = got[lo], got[hi]
                g = ([slerp(a, b, t) for a, b in zip(qa, qb)],
                     [tuple(x + (y - x) * t for x, y in zip(a, b)) for a, b in zip(va, vb)])
        q, v = g
        qs = [cq.get(s) or q_def.get(rot_names[s], (0, 0, 0, 1)) for s in range(total_r)]
        vs = [cv.get(s) or tuple((t_def or {}).get(vec_names[s], (1.0, 1.0, 1.0) if vec_names[s].endswith(".s") else (0.0, 0.0, 0.0))[:3]) for s in range(total_v)]
        for k, s in enumerate(ar):
            qs[s] = q[k]
        for k, s in enumerate(av):
            vs[s] = v[k]
        filled.append((qs, vs))
    return filled, len(idx)


def write_bvh(out, joints, t_def, q_def, rot_names, vec_names, frames, fps):
    children = {i: [] for i in range(len(joints))}
    roots = []
    for i, (_n, parent) in enumerate(joints):
        (children[parent].append(i) if parent >= 0 else roots.append(i))
    rot_index = {n[:-2]: k for k, n in enumerate(rot_names) if n.endswith(".q")}   # "Hips.q" -> "Hips"
    vec_index = {n[:-2]: k for k, n in enumerate(vec_names) if n.endswith(".t")}
    order = []
    lines = ["HIERARCHY"]

    def emit(i, depth):
        name = joints[i][0]
        off = t_def.get(name + ".t", [0, 0, 0])
        ind = "  " * depth
        lines.append("%s%s %s" % (ind, "ROOT" if depth == 0 else "JOINT", name))
        lines.append(ind + "{")
        lines.append("%s  OFFSET %.5f %.5f %.5f" % (ind, off[0], off[1], off[2]))
        if depth == 0 or name in vec_index:
            lines.append(ind + "  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation")
        else:
            lines.append(ind + "  CHANNELS 3 Zrotation Xrotation Yrotation")
        order.append(i)
        if children[i]:
            for c in children[i]:
                emit(c, depth + 1)
        else:
            lines.append(ind + "  End Site")
            lines.append(ind + "  {")
            lines.append(ind + "    OFFSET 0.00000 0.00000 0.00000")
            lines.append(ind + "  }")
        lines.append(ind + "}")

    for r in roots:
        emit(r, 0)
    lines.append("MOTION")
    lines.append("Frames: %d" % len(frames))
    lines.append("Frame Time: %.6f" % (1.0 / fps))
    for qs, vs in frames:
        vals = []
        for i in order:
            name = joints[i][0]
            q = qs[rot_index[name]] if name in rot_index else q_def.get(name + ".q", (0, 0, 0, 1))
            if name in vec_index:
                vals += ["%.5f" % c for c in vs[vec_index[name]][:3]]
            elif i in roots:
                vals += ["%.5f" % c for c in t_def.get(name + ".t", [0, 0, 0])[:3]]
            vals += ["%.4f" % a for a in quat_to_euler_zxy(q)]
        lines.append(" ".join(vals))
    open(out, "w", newline="\n").write("\n".join(lines) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("export")
    ap.add_argument("out_dir")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--min-cover", type=float, default=0.75,
                    help="recorded files: minimum share of a clip's frames seen")
    a = ap.parse_args(argv)
    af = AntFile(common.F)
    rigs = load_rigs(af)
    layouts = clip_layouts(af)
    os.makedirs(a.out_dir, exist_ok=True)

    def convert(anim_id, frames, gaps=False):
        name, layout = layouts.get(anim_id, ("anim_%08x" % anim_id, None))
        if layout is None:
            return "skip %s: channel layout not understood" % name
        joints, t_def, q_def, rot, vec = rigs[layout[0]]
        filled, _real = merge(frames, layout, q_def, rot, vec, t_def, gaps)
        if not filled:
            return "skip %s: no usable frames" % name
        write_bvh(os.path.join(a.out_dir, name + ".bvh"), joints, t_def, q_def, rot, vec, filled, a.fps)
        return None

    n = 0
    if a.export.endswith("anim_frames.bin"):
        rows = []
        for anim_id, (keys, _nrot, _nvec, got) in recorded(a.export).items():
            cover = len(got) / max(keys, 1)
            rows.append((cover, layouts.get(anim_id, ("anim_%08x" % anim_id,))[0], keys))
            if cover < a.min_cover:
                continue
            if convert(anim_id, [got.get(k, bytes(16)) for k in range(keys)], gaps=True) is None:
                n += 1
        rows.sort(reverse=True)
        full = sum(1 for c, _n, _k in rows if c >= 0.999)
        print("%d clips seen, %d complete, %d at least %d%%" % (len(rows), full,
              sum(1 for c, _n, _k in rows if c >= a.min_cover), int(a.min_cover * 100)))
        print("wrote %d BVH file(s) to %s" % (n, a.out_dir))
        return
    latest = {}
    for anim_id, _ptr, _keys, _nrot, _nvec, frames in clips(a.export):
        latest[anim_id] = frames          # a clip can be in the file twice; the last copy wins
    for anim_id, frames in latest.items():
        msg = convert(anim_id, frames)
        if msg:
            print(msg)
        else:
            n += 1
    print("wrote %d BVH file(s) to %s" % (n, a.out_dir))


if __name__ == "__main__":
    main()
