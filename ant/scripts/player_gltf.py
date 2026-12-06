"""Export a player (body, jersey, shoes, photo head) rigged to the animation skeleton, with
animations, as one glTF binary (.glb) - for Blender and the web viewer.

    python player_gltf.py OUT.glb --player KOBE_BRYANT --jersey BRYANT_HOME \\
        [--body AVERAGE] [--shoes AVERAGE_SHOES:NIKE_KOBEVI_HOME_CM] [--side HOME] \\
        [--anims out/bvh_all/dunk_*.bvh ...]  (or --clips NAME ... from the export file)

Textures: the head atlas cell with the neutral front face (the game picks a cell by camera
angle and mood), the jersey's colour map, the shoe colour map. The body texture is a mask the
game tints, so the skin colour is taken from the face photo instead.

Everything here is the game's content: keep the output local.
"""
import argparse
import io
import json
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "editor"))
import anim_to_bvh as ab  # noqa: E402
import common  # noqa: E402
import player_model as pm  # noqa: E402
import textures  # noqa: E402
from antfile import AntFile  # noqa: E402

EXPORT = os.path.join(HERE, "..", "out", "anim_export_all.bin")
HEAD_CELL = (2, 0)          # column, row of the 4 x 2 head atlas: smiling, facing front


class Glb:
    def __init__(self):
        self.g = {"asset": {"version": "2.0", "generator": "nbajam-ofe-tools player_gltf"},
                  "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "skins": [],
                  "accessors": [], "bufferViews": [], "buffers": [], "materials": [], "textures": [],
                  "images": [], "samplers": [{"magFilter": 9729, "minFilter": 9987}], "animations": []}
        self.bin = bytearray()

    def view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.bin += data
        self.g["bufferViews"].append(v)
        return len(self.g["bufferViews"]) - 1

    def accessor(self, arr, kind, ctype, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        a = {"bufferView": self.view(arr.tobytes(), target), "componentType": ctype,
             "count": int(arr.shape[0]), "type": kind}
        if minmax:
            a["min"] = [float(x) for x in arr.reshape(arr.shape[0], -1).min(0)]
            a["max"] = [float(x) for x in arr.reshape(arr.shape[0], -1).max(0)]
        self.g["accessors"].append(a)
        return len(self.g["accessors"]) - 1

    def image(self, img, name):
        buf = io.BytesIO()
        img.save(buf, "PNG")
        self.g["images"].append({"bufferView": self.view(buf.getvalue()), "mimeType": "image/png", "name": name})
        self.g["textures"].append({"source": len(self.g["images"]) - 1, "sampler": 0})
        return len(self.g["textures"]) - 1

    def material(self, name, tex=None, color=(1, 1, 1, 1), blend=False, double=False):
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": list(color), "metallicFactor": 0.0,
                                                     "roughnessFactor": 0.85}}
        if tex is not None:
            m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": tex}
        if blend:
            m["alphaMode"] = "BLEND"
        if double:
            m["doubleSided"] = True
        self.g["materials"].append(m)
        return len(self.g["materials"]) - 1

    def write(self, path):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.g["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.g, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(self.bin))
        out += struct.pack("<II", len(js), 0x4E4F534A) + js
        out += struct.pack("<II", len(self.bin), 0x004E4942) + bytes(self.bin)
        open(path, "wb").write(out)
        return len(out)


def skin_tone(head_img):
    """Median colour of the face photo's skin-ish pixels (opaque, not white, not dark)."""
    a = np.asarray(head_img.convert("RGBA")).reshape(-1, 4).astype(float)
    ok = (a[:, 3] > 200) & (a[:, :3].sum(1) < 600) & (a[:, :3].sum(1) > 120)
    if ok.sum() < 50:
        return (0.6, 0.45, 0.33)
    return tuple(np.median(a[ok, :3], axis=0) / 255.0)


def srgb_to_linear(c):
    c = np.asarray(c)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def tex_image(parts, name):
    return textures.to_image(parts.raw(name)).convert("RGBA")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--player", required=True, help="e.g. KOBE_BRYANT (head/ textures prefix)")
    ap.add_argument("--jersey", help="jersey texture prefix, e.g. BRYANT_HOME (-> BRYANT_HOME_JERSEY_CM)")
    ap.add_argument("--side", default="HOME")
    ap.add_argument("--body", default="AVERAGE")
    ap.add_argument("--neck", default="UNECK",
                    help="jersey mesh: UNECK, VNECK, TNECK, VTAB; '' = plain JERSEY (other texture layout)")
    ap.add_argument("--shoes", default="AVERAGE_SHOES", help="MODEL[:TEXTURE]")
    ap.add_argument("--clips", nargs="*", default=[], help="clip names from the export file")
    ap.add_argument("--all-clips", action="store_true")
    ap.add_argument("--export", default=EXPORT, help="the clips exported from the game (anim_export.bin)")
    a = ap.parse_args(argv)

    af = AntFile(common.F)
    joints, t_def, q_def, rot, vec = ab.rig_info(af, ab.RIG)
    parts = pm.Parts()
    g = Glb()

    # skeleton: one node per rig joint, rest pose as local TRS
    for name, parent in joints:
        name = name or "joint"
        q = q_def.get(name + ".q", (0, 0, 0, 1))
        n = float(np.linalg.norm(q)) or 1.0
        g.g["nodes"].append({"name": name, "translation": [float(x) for x in t_def.get(name + ".t", (0, 0, 0))[:3]],
                             "rotation": [float(x) / n for x in q]})
    for i, (_name, parent) in enumerate(joints):
        if parent >= 0:
            g.g["nodes"][parent].setdefault("children", []).append(i)
    roots = [i for i, (_n, p) in enumerate(joints) if p < 0]
    g.g["scenes"][0]["nodes"] += roots
    node_of = {name: i for i, (name, _p) in enumerate(joints)}

    # textures
    head_full = tex_image(parts, "%s_%s_HEAD_DIF" % (a.player, a.side))
    cw, ch = head_full.width // 4, head_full.height // 2
    head = head_full.crop((HEAD_CELL[0] * cw, HEAD_CELL[1] * ch, (HEAD_CELL[0] + 1) * cw, (HEAD_CELL[1] + 1) * ch))
    skin = tuple(srgb_to_linear(skin_tone(head)))
    mat_skin = g.material("skin", color=(*skin, 1.0))
    # the whole atlas goes in: the viewer picks front / side / back cells by camera angle
    mat_head = g.material("head", g.image(head_full, "head_atlas"), blend=True, double=True)
    # a player's own jersey (BRYANT_HOME -> BRYANT_HOME_JERSEY_CM) or any texture by its full name
    # (a team's, DAL_CURRENT_HOME_CM)
    jersey_tex = None
    if a.jersey:
        jersey_tex = a.jersey + "_JERSEY_CM" if a.jersey + "_JERSEY_CM" in parts.by else a.jersey
    mat_jersey = g.material("jersey", g.image(tex_image(parts, jersey_tex), "jersey") if jersey_tex else None,
                            color=(1, 1, 1, 1) if jersey_tex else (0.75, 0.15, 0.12, 1), double=True)
    shoe_model, _, shoe_tex = a.shoes.partition(":")
    mat_shoes = g.material("shoes", g.image(tex_image(parts, shoe_tex), "shoes") if shoe_tex else None,
                           color=(1, 1, 1, 1) if shoe_tex else (0.9, 0.9, 0.9, 1))

    jersey_part = "%s_JERSEY%s" % (a.body, "_" + a.neck if a.neck else "")
    pieces = [("%s_BODY" % a.body, mat_skin), (jersey_part, mat_jersey), (shoe_model, mat_shoes),
              ("%s_HEAD" % a.body, mat_head)]
    for part_name, mat in pieces:
        p = parts.part(part_name)
        if "bones" not in p:
            print("skip %s: no skinning" % part_name)
            continue
        n = len(p["pos"])
        infl = p["weights"].shape[1]
        jw = np.zeros((n, 4), np.float32)
        jw[:, :infl] = p["weights"]
        jw /= jw.sum(1, keepdims=True) + 1e-12
        ji = np.zeros((n, 4), np.uint8)
        ji[:, :infl] = p["bone_index"]
        attrs = {"POSITION": g.accessor(p["pos"].astype(np.float32), "VEC3", 5126, 34962, True),
                 "JOINTS_0": g.accessor(ji, "VEC4", 5121, 34962),
                 "WEIGHTS_0": g.accessor(jw, "VEC4", 5126, 34962)}
        if p.get("normal") is not None:
            nrm = p["normal"].astype(np.float32)
            nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
            attrs["NORMAL"] = g.accessor(nrm, "VEC3", 5126, 34962)
        if p.get("uv") is not None:
            uv = p["uv"].astype(np.float32)
            if mat == mat_head:      # the quad shows one cell of the 4 x 2 atlas (for Blender)
                uv = (uv + np.array(HEAD_CELL, np.float32)) / np.array([4, 2], np.float32)
            attrs["TEXCOORD_0"] = g.accessor(uv, "VEC2", 5126, 34962)
        idx = g.accessor(p["tris"].astype(np.uint16).reshape(-1), "SCALAR", 5123, 34963)
        g.g["meshes"].append({"name": part_name, "primitives": [{"attributes": attrs, "indices": idx, "material": mat}]})
        ibm = np.stack([m.T.reshape(-1) for m in p["inv_bind"]]).astype(np.float32)   # column-major
        g.g["skins"].append({"name": part_name, "joints": [node_of[b] for b in p["bones"]],
                             "inverseBindMatrices": g.accessor(ibm, "MAT4", 5126), "skeleton": roots[0]})
        g.g["nodes"].append({"name": part_name, "mesh": len(g.g["meshes"]) - 1, "skin": len(g.g["skins"]) - 1})
        g.g["scenes"][0]["nodes"].append(len(g.g["nodes"]) - 1)

    # animations from the export file
    if a.clips or a.all_clips:
        layouts = ab.clip_layouts(af)
        want = set(a.clips)
        latest = {}
        for aid, _p, _k, _nr, _nv, frames in ab.clips(a.export):
            name, layout = layouts.get(aid, (None, None))
            if layout and layout[0] == ab.RIG and (a.all_clips or name in want):
                latest[name] = (layout, frames)
        rq = {n[:-2]: k for k, n in enumerate(rot) if n.endswith(".q")}
        vt = {n[:-2]: k for k, n in enumerate(vec) if n.endswith(".t")}
        for name in sorted(latest):
            layout, frames = latest[name]
            filled, _ = ab.merge(frames, layout, q_def, rot, vec, t_def)
            times = g.accessor(np.arange(len(filled), dtype=np.float32)[:, None] / 30.0, "SCALAR", 5126, None, True)
            samplers, channels = [], []
            for jname, node in node_of.items():
                if jname in rq:
                    qs = np.array([f[0][rq[jname]] for f in filled], np.float32)
                    qs /= np.linalg.norm(qs, axis=1, keepdims=True) + 1e-12
                    for k in range(1, len(qs)):          # keep neighbours in the same hemisphere
                        if np.dot(qs[k], qs[k - 1]) < 0:
                            qs[k] = -qs[k]
                    samplers.append({"input": times, "output": g.accessor(qs, "VEC4", 5126), "interpolation": "LINEAR"})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": "rotation"}})
                if jname in vt:
                    ts = np.array([f[1][vt[jname]][:3] for f in filled], np.float32)
                    samplers.append({"input": times, "output": g.accessor(ts, "VEC3", 5126), "interpolation": "LINEAR"})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": "translation"}})
            g.g["animations"].append({"name": name, "samplers": samplers, "channels": channels})
        missing = want - set(latest)
        if missing:
            print("not found (or not player-rig clips):", ", ".join(sorted(missing)))

    size = g.write(a.out)
    print("wrote %s: %d parts, %d animations, %.1f MB" % (a.out, len(g.g["meshes"]), len(g.g["animations"]), size / 1e6))


if __name__ == "__main__":
    main()
