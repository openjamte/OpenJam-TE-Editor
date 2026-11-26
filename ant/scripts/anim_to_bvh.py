"""Turn clips exported from the running game (OpenJam build, NBAJAM_ANIM_EXPORT=1 ->
anim_export.bin) into BVH files for Blender and other tools.

    python anim_to_bvh.py anim_export.bin OUT_DIR [--fps 30]

The game hands back each frame as the rig's animated slots in AnimRig order (layout assets of
LayoutHierarchyAsset "AnimRig", minus the trajectory deltas): 66 rotations (x y z w, big-endian
floats), then the vectors. Joints the clip doesn't animate keep the rig's default rotation;
bone offsets come from the rig's default translations (DefaultVector3Values "<joint>.t").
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


def rig_info(af):
    by = {(a.tname, a.name): a for a in af.assets}
    skel = af.decode(by[("SkeletonAsset", RIG)])
    joints = [(j["JointName"], j["ParentIndex"]) for j in skel["Joints"]]
    rig = af.decode(by[("RigAsset", RIG)])
    t_def = {d["DofName"].split(".", 1)[-1]: d["Value"][:3] for d in rig["DefaultVector3Values"]}
    q_def = {d["DofName"].split(".", 1)[-1]: d["Value"] for d in rig["DefaultVector4Values"]}
    h = af.decode(by[("LayoutHierarchyAsset", "AnimRig")])
    slots = []
    for la in h["LayoutAssets"]:
        m = re.match(r'(\w+) "(.*)"', la)
        lv = af.decode(by[(m.group(1), m.group(2))])
        slots += [(s["Name"], s["Type"]) for s in lv.get("Slots", [])]
    rot = [n for n, t in slots if t == 13 and n != "deltaQ"]
    vec = [n for n, t in slots if t == 12 and n != "deltaT"]
    return joints, t_def, q_def, rot, vec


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


def fill_gaps(frames, nrot, nvec):
    """[(quats, vecs) or None]: frames the export couldn't get (the decoder hands back four of
    every eight) are interpolated from the nearest real ones on each side."""
    def real(fr):
        q = [struct.unpack_from(">4f", fr, 16 * k) for k in range(nrot)]
        if not q or abs(sum(v * v for v in q[min(2, nrot - 1)]) - 1) > 1e-3:
            return None
        v = [struct.unpack_from(">4f", fr, 16 * nrot + 16 * k)[:3] for k in range(nvec)]
        return q, v
    got = [real(fr) for fr in frames]
    idx = [i for i, g in enumerate(got) if g]
    if not idx:
        return None, 0
    out = []
    for i, g in enumerate(got):
        if g:
            out.append(g)
            continue
        lo = max((j for j in idx if j < i), default=None)
        hi = min((j for j in idx if j > i), default=None)
        if lo is None or hi is None:
            out.append(got[lo if hi is None else hi])
            continue
        t = (i - lo) / (hi - lo)
        qa, va = got[lo]
        qb, vb = got[hi]
        out.append(([slerp(a, b, t) for a, b in zip(qa, qb)],
                    [tuple(x + (y - x) * t for x, y in zip(a, b)) for a, b in zip(va, vb)]))
    return out, len(idx)


def write_bvh(out, joints, t_def, q_def, rot_names, vec_names, frames, fps):
    children = {i: [] for i in range(len(joints))}
    roots = []
    for i, (_n, parent) in enumerate(joints):
        (children[parent].append(i) if parent >= 0 else roots.append(i))
    order = []
    lines = ["HIERARCHY"]

    def emit(i, depth):
        name = joints[i][0]
        off = t_def.get(name + ".t", [0, 0, 0])
        ind = "  " * depth
        lines.append("%s%s %s" % (ind, "ROOT" if depth == 0 else "JOINT", name))
        lines.append(ind + "{")
        lines.append("%s  OFFSET %.5f %.5f %.5f" % (ind, off[0], off[1], off[2]))
        if depth == 0:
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
    rot_index = {n[:-2]: k for k, n in enumerate(rot_names)}       # "Hips.q" -> "Hips"
    vec_index = {n[:-2]: k for k, n in enumerate(vec_names)}
    nrot = len(rot_names)
    for qs, vs in frames:
        vals = []
        for i in order:
            name = joints[i][0]
            q = qs[rot_index[name]] if name in rot_index else q_def.get(name + ".q", (0, 0, 0, 1))
            if i == order[0]:
                pos = vs[vec_index[name]] if name in vec_index else t_def.get(name + ".t", [0, 0, 0])
                vals += ["%.5f" % c for c in pos[:3]]
            vals += ["%.4f" % a for a in quat_to_euler_zxy(q)]
        lines.append(" ".join(vals))
    open(out, "w", newline="\n").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("export")
    ap.add_argument("out_dir")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--min-cover", type=float, default=0.75,
                    help="recorded files: minimum share of a clip's frames seen")
    a = ap.parse_args()
    af = AntFile(common.F)
    joints, t_def, q_def, rot, vec = rig_info(af)
    names = {}
    for asset in af.assets:
        if asset.tname == "Vbr2AnimationAsset":
            v = af.decode(asset)
            names[v["<BaseClass>"]["AnimId"]] = asset.name.replace(" Anim", "")
    os.makedirs(a.out_dir, exist_ok=True)
    n = 0
    if a.export.endswith("anim_frames.bin"):
        rows = []
        for anim_id, (keys, nrot, nvec, got) in recorded(a.export).items():
            cover = len(got) / max(keys, 1)
            rows.append((cover, names.get(anim_id, "anim_%08x" % anim_id), keys))
            if cover < a.min_cover:
                continue
            frames = [got.get(k, bytes(16)) for k in range(keys)]
            if nrot != len(rot):
                continue
            filled, real = fill_gaps(frames, nrot, len(vec))
            if filled:
                write_bvh(os.path.join(a.out_dir, names.get(anim_id, "anim_%08x" % anim_id) + ".bvh"),
                          joints, t_def, q_def, rot, vec, filled, a.fps)
                n += 1
        rows.sort(reverse=True)
        full = sum(1 for c, _n, _k in rows if c >= 0.999)
        print("%d clips seen, %d complete, %d at least %d%%" % (len(rows), full,
              sum(1 for c, _n, _k in rows if c >= a.min_cover), int(a.min_cover * 100)))
        print("wrote %d BVH file(s) to %s" % (n, a.out_dir))
        return
    for anim_id, _ptr, keys, nrot, nvec, frames in clips(a.export):
        name = names.get(anim_id, "anim_%08x" % anim_id)
        if nrot != len(rot):
            print("skip %s: %d rotations (rig has %d)" % (name, nrot, len(rot)))
            continue
        filled, real = fill_gaps(frames, nrot, len(vec))
        if not filled:
            print("skip %s: no usable frames" % name)
            continue
        write_bvh(os.path.join(a.out_dir, name + ".bvh"), joints, t_def, q_def, rot, vec, filled, a.fps)
        n += 1
    print("wrote %d BVH file(s) to %s" % (n, a.out_dir))


if __name__ == "__main__":
    main()
