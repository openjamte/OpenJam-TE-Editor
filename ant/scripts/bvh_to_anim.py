"""Turn BVH files into replacement animations for the game (OpenJam build, NBAJAM_ANIM_REPLACE=1).

    python bvh_to_anim.py OUT.bin TARGET=source.bvh [TARGET=source.bvh ...] [--keep-length | --loop]

TARGET is the clip to replace, by name (e.g. tipoff_idle_offball_a). The source BVH can be
any of ours (ant/out/bvh_all), or one edited in Blender - joints are matched by name, so it
needs our skeleton. It's resampled to the target's frame count (the game times the clip by
it) unless --keep-length is given and the counts already match; --loop repeats the source at
its own speed instead of stretching it.

Only the channels the target clip animates are written: joints it holds constant stay as
they are in the game. Copy OUT.bin next to nbajam_ofe.exe as anim_replace.bin.
"""
import argparse
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anim_to_bvh as ab  # noqa: E402
import common  # noqa: E402
from antfile import AntFile  # noqa: E402
from bvh_gif import parse  # noqa: E402


def euler_zxy_to_quat(z, x, y):
    """BVH 'Zrotation Xrotation Yrotation' degrees (R = Rz*Rx*Ry) -> quaternion (x, y, z, w)."""
    def axis(i, deg):
        h = math.radians(deg) / 2
        v = [0.0, 0.0, 0.0]
        v[i] = math.sin(h)
        return (v[0], v[1], v[2], math.cos(h))

    def mul(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return (aw * bx + ax * bw + ay * bz - az * by,
                aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw,
                aw * bw - ax * bx - ay * by - az * bz)
    return mul(mul(axis(2, z), axis(0, x)), axis(1, y))


def bvh_poses(path):
    """[(rotation per joint name, local translation per joint name)] for each frame."""
    joints, frames, _ft = parse(path)
    out = []
    for fr in frames:
        p, rots, trans = 0, {}, {}
        for j in joints:
            vals = {}
            for ch in j.get("ch", []):
                vals[ch] = fr[p]
                p += 1
            name = j["name"]
            if "Zrotation" in vals:
                rots[name] = euler_zxy_to_quat(vals["Zrotation"], vals["Xrotation"], vals["Yrotation"])
            if "Xposition" in vals:
                trans[name] = (vals["Xposition"], vals["Yposition"], vals["Zposition"])
            else:
                trans[name] = tuple(j.get("off", (0.0, 0.0, 0.0)))
        out.append((rots, trans))
    return out


def resample(poses, n):
    if len(poses) == n:
        return poses
    out = []
    for i in range(n):
        t = i * (len(poses) - 1) / max(n - 1, 1)
        a, b = int(t), min(int(t) + 1, len(poses) - 1)
        f = t - a
        (ra, ta), (rb, tb) = poses[a], poses[b]
        out.append(({k: ab.slerp(ra[k], rb[k], f) for k in ra},
                    {k: tuple(x + (y - x) * f for x, y in zip(ta[k], tb[k])) for k in ta}))
    return out


def frames_for(layout, rot_names, vec_names, poses):
    """The target clip's animated channels, in the game's layout, for each pose."""
    _rig, ar, av, _cq, _cv = layout
    out = []
    missing = set()
    for rots, trans in poses:
        b = bytearray()
        for s in ar:
            name = rot_names[s][:-2]
            q = rots.get(name)
            if q is None:
                missing.add(name)
                q = (0.0, 0.0, 0.0, 1.0)
            b += struct.pack(">4f", *q)
        for s in av:
            name, kind = vec_names[s].rsplit(".", 1)
            if kind == "t" and name in trans:
                v = trans[name]
            else:
                if kind == "t":
                    missing.add(name)
                v = (1.0, 1.0, 1.0) if kind == "s" else (0.0, 0.0, 0.0)
            b += struct.pack(">4f", v[0], v[1], v[2], 0.0)
        out.append(bytes(b))
    return out, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("pairs", nargs="+", help="TARGET_CLIP=source.bvh")
    ap.add_argument("--keep-length", action="store_true")
    ap.add_argument("--loop", action="store_true", help="repeat the source to fill the target")
    a = ap.parse_args()
    af = AntFile(common.F)
    rigs = ab.load_rigs(af)
    layouts = ab.clip_layouts(af)
    by_name = {name: (aid, lay) for aid, (name, lay) in layouts.items()}
    keys_of = {}
    for asset in af.assets:
        if asset.tname == "Vbr2AnimationAsset":
            d = af.decode(asset)
            keys_of[d["<BaseClass>"]["AnimId"]] = d["NumKeys"]
    with open(a.out, "wb") as f:
        for pair in a.pairs:
            target, src = pair.split("=", 1)
            if target not in by_name:
                sys.exit("no clip named %s" % target)
            aid, layout = by_name[target]
            _joints, _t, _q, rot, vec = rigs[layout[0]]
            poses = bvh_poses(src)
            keys = keys_of[aid]
            if a.keep_length and len(poses) != keys:
                sys.exit("%s has %d frames, %s has %d" % (src, len(poses), target, keys))
            fitted = [poses[i % len(poses)] for i in range(keys)] if a.loop else resample(poses, keys)
            frames, missing = frames_for(layout, rot, vec, fitted)
            nbytes = len(frames[0])
            f.write(struct.pack("<4I", 0x4C504552, aid, keys, nbytes))
            for fr in frames:
                f.write(fr)
            print("%s <- %s: %d frames (source %d), %d rotations + %d vectors%s" % (
                target, os.path.basename(src), keys, len(poses), len(layout[1]), len(layout[2]),
                ("; not in the BVH, left at rest: " + ", ".join(sorted(missing))) if missing else ""))


if __name__ == "__main__":
    main()
