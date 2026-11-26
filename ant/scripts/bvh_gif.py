"""Render a BVH clip as an animated GIF: a shaded 3D stick figure on a floor grid, with the
camera slowly orbiting. Left side blue, right side red.

    python bvh_gif.py clip.bvh out.gif [--size 480] [--orbit 90]
"""
import argparse
import math

from PIL import Image, ImageDraw

SKIP = {"Reference", "AITrajectory", "Trajectory", "TrajectoryEnd", None}


def parse(path):
    lines = open(path).read().split("\n")
    joints, stack, i = [], [], 0
    while not lines[i].startswith("MOTION"):
        t = lines[i].split()
        if t and t[0] in ("ROOT", "JOINT"):
            joints.append({"name": t[1], "parent": stack[-1] if stack else -1})
        elif t and t[0] == "End":
            joints.append({"name": None, "parent": stack[-1]})
        elif t and t[0] == "{":
            stack.append(len(joints) - 1)
        elif t and t[0] == "}":
            stack.pop()
        elif t and t[0] == "OFFSET":
            joints[stack[-1]]["off"] = tuple(map(float, t[1:4]))
        elif t and t[0] == "CHANNELS":
            joints[stack[-1]]["ch"] = t[2:]
        i += 1
    ft = float(lines[i + 2].split()[-1])
    frames = [list(map(float, l.split())) for l in lines[i + 3:] if l.strip()]
    return joints, frames, ft


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return {"X": ((1, 0, 0), (0, c, -s), (0, s, c)), "Y": ((c, 0, s), (0, 1, 0), (-s, 0, c)),
            "Z": ((c, -s, 0), (s, c, 0), (0, 0, 1))}[axis]


def mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def app(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


def pose(joints, fr):
    p, world = 0, []
    for j in joints:
        R, pos = ((1, 0, 0), (0, 1, 0), (0, 0, 1)), (0.0, 0.0, 0.0)
        for ch in j.get("ch", []):
            v = fr[p]
            p += 1
            if ch.endswith("position"):
                pos = tuple(v if "XYZ"[k] == ch[0] else pos[k] for k in range(3))
            else:
                R = mul(R, rot(ch[0], v))
        if j["parent"] < 0:
            world.append((R, pos))
        else:
            PR, PP = world[j["parent"]]
            has_pos = any(ch.endswith("position") for ch in j.get("ch", []))
            o = app(PR, pos if has_pos else j.get("off", (0, 0, 0)))   # position channels replace the offset
            world.append((mul(PR, R), tuple(PP[k] + o[k] for k in range(3))))
    return [w[1] for w in world]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bvh")
    ap.add_argument("out")
    ap.add_argument("--size", type=int, default=480)
    ap.add_argument("--orbit", type=float, default=90.0, help="degrees the camera turns over the clip")
    a = ap.parse_args()
    joints, frames, ft = parse(a.bvh)
    body = [i for i, j in enumerate(joints) if j["name"] not in SKIP and joints[j["parent"]]["name"] not in SKIP] \
        if joints else []
    poses = [pose(joints, f) for f in frames]
    pts = [p for ps in poses for i, p in enumerate(ps) if joints[i]["name"] not in SKIP]
    up = 1   # Y up (the rig's Hips offset is along Y)
    lo = [min(p[k] for p in pts) for k in range(3)]
    hi = [max(p[k] for p in pts) for k in range(3)]
    centre = [(lo[k] + hi[k]) / 2 for k in range(3)]
    floor = lo[up]
    extent = max(hi[k] - lo[k] for k in range(3)) or 1.0
    S = a.size
    scale = 0.75 * S / extent
    images = []
    for n, ps in enumerate(poses):
        yaw = math.radians(-30 + a.orbit * n / max(1, len(poses) - 1))
        cy, sy = math.cos(yaw), math.sin(yaw)
        pitch = math.radians(12)
        cp, sp = math.cos(pitch), math.sin(pitch)

        def proj(p):
            x, y, z = (p[0] - centre[0], p[1] - centre[1], p[2] - centre[2])
            x, z = x * cy + z * sy, -x * sy + z * cy
            y, z = y * cp - z * sp, y * sp + z * cp
            return S / 2 + x * scale, S * 0.55 - y * scale, z

        img = Image.new("RGB", (S, S), (248, 248, 250))
        d = ImageDraw.Draw(img)
        g = extent * 0.8
        for k in range(-4, 5):  # floor grid
            t = k / 4 * g
            for a0, b0 in (((t, -g), (t, g)), ((-g, t), (g, t))):
                A = proj((centre[0] + a0[0], floor, centre[2] + a0[1]))
                B = proj((centre[0] + b0[0], floor, centre[2] + b0[1]))
                d.line([A[:2], B[:2]], fill=(215, 215, 222), width=1)
        segs = []
        for i in body:
            A, B = proj(ps[joints[i]["parent"]]), proj(ps[i])
            name = joints[i]["name"] or ""
            col = (40, 90, 220) if name.startswith("Left") else (220, 50, 50) if name.startswith("Right") else (30, 30, 30)
            segs.append(((A[2] + B[2]) / 2, A, B, col))
        for _z, A, B, col in sorted(segs, key=lambda s: s[0]):
            d.line([A[:2], B[:2]], fill=col, width=4)
        head = [ps[i] for i, j in enumerate(joints) if j["name"] == "Head"]
        if head:
            H = proj(head[0])
            r = extent * 0.035 * scale
            d.ellipse([H[0] - r, H[1] - r * 1.2, H[0] + r, H[1] + r * 0.8], outline=(30, 30, 30), width=3)
        d.text((8, 8), "frame %d/%d" % (n + 1, len(poses)), fill=(90, 90, 90))
        images.append(img)
    images[0].save(a.out, save_all=True, append_images=images[1:], duration=int(ft * 1000), loop=0)
    print("wrote %s (%d frames)" % (a.out, len(images)))


if __name__ == "__main__":
    main()
