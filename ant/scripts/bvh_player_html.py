"""Bake BVH clips into one self-contained HTML player (canvas, no libraries, no network).

    python bvh_player_html.py OUT.html clip1.bvh [clip2.bvh ...]

Joint world positions are computed here (forward kinematics), so the page only draws lines.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bvh_gif import SKIP, parse, pose  # noqa: E402

PAGE = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>NBA JAM OFE animations</title>
<style>
 body{margin:0;background:#15171c;color:#ddd;font:14px system-ui,sans-serif;overflow:hidden}
 #bar{display:flex;gap:10px;align-items:center;padding:8px 10px;background:#1d2027;flex-wrap:wrap}
 select,button{background:#2a2e38;color:#ddd;border:1px solid #444;border-radius:4px;padding:4px 8px}
 #scrub{flex:1;min-width:150px} #info{color:#99a;font-size:12px}
 canvas{display:block;cursor:grab}
</style></head><body>
<div id="bar"><select id="clip"></select><button id="play">Pause</button><button id="mode">Stick figure</button>
<input id="scrub" type="range" min="0" value="0">
<select id="head"></select><select id="speed"><option>0.25</option><option>0.5</option><option selected>1</option><option>2</option></select>
<span id="info"></span></div>
<canvas id="c"></canvas>
<script>
const CLIPS = __DATA__;
const cv = document.getElementById("c"), g = cv.getContext("2d");
const sel = document.getElementById("clip"), scrub = document.getElementById("scrub");
let clip = null, t = 0, playing = true, yaw = -0.6, pitch = 0.25, last = performance.now(), drag = null;
CLIPS.forEach((c, i) => sel.add(new Option(c.name + " (" + c.frames.length + ")", i)));
function resize(){ cv.width = innerWidth; cv.height = innerHeight - document.getElementById("bar").offsetHeight; }
addEventListener("resize", resize); resize();
function pick(i){ if (clip) { clip.cf = null; } clip = CLIPS[i]; t = 0; scrub.max = clip.frames.length - 1;
  // centre and size over the whole clip
  let lo=[1e9,1e9,1e9], hi=[-1e9,-1e9,-1e9];
  clip.frames.forEach(f => f.forEach(p => { for (let k=0;k<3;k++){ lo[k]=Math.min(lo[k],p[k]); hi[k]=Math.max(hi[k],p[k]); } }));
  clip.c = [(lo[0]+hi[0])/2,(lo[1]+hi[1])/2,(lo[2]+hi[2])/2]; clip.floor = lo[1];
  clip.ext = Math.max(hi[0]-lo[0], hi[1]-lo[1], hi[2]-lo[2]) || 1;
  document.getElementById("info").textContent = (clip.frames.length/30).toFixed(2) + " s at 30 fps"; }
sel.onchange = () => pick(+sel.value); pick(0);
document.getElementById("play").onclick = e => { playing = !playing; e.target.textContent = playing ? "Pause" : "Play"; };
scrub.oninput = () => { playing = false; document.getElementById("play").textContent = "Play"; t = +scrub.value; };
cv.onpointerdown = e => { drag = [e.clientX, e.clientY, yaw, pitch]; cv.setPointerCapture(e.pointerId); };
cv.onpointermove = e => { if (drag) { yaw = drag[2] + (e.clientX - drag[0]) * 0.01;
  pitch = Math.max(-1.2, Math.min(1.2, drag[3] + (e.clientY - drag[1]) * 0.01)); } };
cv.onpointerup = () => drag = null;
function proj(p){ const s = Math.min(cv.width, cv.height) * 0.8 / clip.ext;
  let x=p[0]-clip.c[0], y=p[1]-clip.c[1], z=p[2]-clip.c[2];
  const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch);
  [x, z] = [x*cy + z*sy, -x*sy + z*cy]; [y, z] = [y*cp - z*sp, y*sp + z*cp];
  return [cv.width/2 + x*s, cv.height*0.55 - y*s, z]; }

// photo heads, as in the game: a flat card facing the camera, its photo picked by angle
const HEADS = __HEADS__;
let headImg = null;
const hsel = document.getElementById("head");
hsel.add(new Option("No head", "-1")); HEADS.forEach((h, i) => hsel.add(new Option(h.name, i)));
function setHead(i){ if (i < 0) { headImg = null; return; } const im = new Image(); im.src = HEADS[i].src; headImg = im; }
hsel.value = HEADS.length ? "0" : "-1"; setHead(+hsel.value); hsel.onchange = () => setHead(+hsel.value);
// world-space direction towards the viewer (proj's depth axis)
function towardViewer(){ const cy=Math.cos(yaw), sy=Math.sin(yaw), cp=Math.cos(pitch), sp=Math.sin(pitch); return [-sy*cp, sp, cy*cp]; }
function headSprite(f){   // [depth, draw] or null
  const n = clip.names, h = n.indexOf("Head"), k = n.indexOf("Neck"), la = n.indexOf("LeftArm"), ra = n.indexOf("RightArm");
  if (!headImg || !headImg.complete || !headImg.naturalWidth || h < 0 || clip.hoop) return null;
  if (clip.L === undefined) clip.L = unitLength();
  const U = clip.L / 1.82, H = f[h];         // rig units: thigh 1.82, card 3.5 wide, centre 1.57 up the head
  let up = [0, 1, 0];
  if (k >= 0) { const d = [H[0]-f[k][0], H[1]-f[k][1], H[2]-f[k][2]], l = Math.hypot(d[0], d[1], d[2]); if (l > 1e-3) up = d.map(v => v / l); }
  const C = [H[0] + up[0]*1.57*U, H[1] + up[1]*1.57*U, H[2] + up[2]*1.57*U];
  let col = 2, row = 0, mirror = false;      // front, smiling
  if (la >= 0 && ra >= 0) {
    const lx = f[la][0]-f[ra][0], lz = f[la][2]-f[ra][2], fwd = [-lz, 0, lx], rgt = [-lx, 0, -lz], c = towardViewer();
    const ang = Math.atan2(c[0]*rgt[0] + c[2]*rgt[2], c[0]*fwd[0] + c[2]*fwd[2]) * 180 / Math.PI;
    if (Math.abs(ang) > 125) { col = 2; row = 1; }                       // back of the head
    else if (Math.abs(ang) > 55) { col = 1; row = 1; mirror = ang < 0; } // profile
  }
  const P = proj(C), s = Math.min(cv.width, cv.height) * 0.8 / clip.ext, sz = 3.5 * U * s;
  const cw = headImg.naturalWidth / 4, ch = headImg.naturalHeight / 2;
  return [P[2] + 0.54 * U, () => { g.save(); g.translate(P[0], P[1]); if (mirror) g.scale(-1, 1);
    g.drawImage(headImg, col*cw, row*ch, cw, ch, -sz/2, -sz/2, sz, sz); g.restore(); }];
}

let solid = true;
document.getElementById("mode").onclick = e => { solid = !solid; e.target.textContent = solid ? "Stick figure" : "Mannequin"; };
const JERSEY = [200, 55, 45], SKIN = [176, 122, 82], SHOE = [236, 236, 236], METAL = [120, 124, 132],
      RIM = [255, 106, 26], NET = [235, 235, 235], BOARD = [210, 225, 240];
// radius (in thigh lengths) and colour of the segment ending at each joint
function part(n) {
  const side = n.replace(/^(Left|Right)/, "");
  const T = {
    Spine: [0.36, JERSEY], Spine1: [0.34, JERSEY], Spine2: [0.36, JERSEY], Spine3: [0.38, JERSEY], Spine4: [0.38, JERSEY],
    Neck: [0.2, JERSEY], Head: [0.12, SKIN], Head_End: [0.24, SKIN],
    UpLeg: [0.28, JERSEY], UpLegTwist: [0.2, JERSEY], Leg: [0.2, JERSEY], Foot: [0.13, SKIN],
    ToeBase: [0.11, SHOE], FootEnd: [0.09, SHOE],
    Shoulder: [0.2, JERSEY], Arm: [0.17, JERSEY], ArmTwist: [0.12, SKIN], Arm_Scale: [0.12, SKIN],
    ForeArm: [0.12, SKIN], ForeArmTwist: [0.1, SKIN], ForeArm_Scale: [0.1, SKIN], Hand: [0.1, SKIN], HandMiddle1: [0.1, SKIN],
    Root: [0.3, METAL], Arm_: [0.3, METAL], Backboard: [0.22, BOARD], Hoop: [0.07, RIM], Hoop_End: [0.07, RIM],
    Net_Upper: [0.06, NET], Net_Middle: [0.06, NET], Net_Lower: [0.05, NET], Net_End: [0.04, NET],
  };
  if (clip.hoop && n === "Arm") return T.Arm_;
  return T[n] || T[side] || [0.08, clip.hoop ? METAL : SKIN];
}
function rgb(c, k) { return "rgb(" + c.map(v => Math.max(0, Math.min(255, Math.round(v * k)))).join(",") + ")"; }
function unitLength() {
  const n = clip.names, f = clip.frames[0], a = n.indexOf("LeftUpLeg"), b = n.indexOf("LeftLeg");
  clip.hoop = a < 0;
  if (a < 0 || b < 0) return 1.82;            // hoop rig: same world units as the players
  return Math.hypot(f[a][0]-f[b][0], f[a][1]-f[b][1], f[a][2]-f[b][2]) || 1.82;
}
function drawSolid(f) {
  if (clip.L === undefined) clip.L = unitLength();
  const s = Math.min(cv.width, cv.height) * 0.8 / clip.ext, L = clip.L, items = [];
  const fl = p => [p[0], clip.floor, p[2]];
  // shadows on the floor first
  g.lineCap = "round"; g.strokeStyle = "rgba(0,0,0,0.22)";
  for (const [i, p] of clip.bones) { const r = part(clip.names[i])[0] * L * s, A = proj(fl(f[p])), B = proj(fl(f[i]));
    g.lineWidth = 2 * r; g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.stroke(); }
  const hd = headSprite(f);
  for (const [i, p] of clip.bones) { if (hd && clip.names[i] === "Head_End") continue;
    const A = proj(f[p]), B = proj(f[i]); items.push([(A[2] + B[2]) / 2, A, B, part(clip.names[i])]); }
  if (hd) items.push([hd[0], null, null, null, false, hd[1]]);
  if (clip.ball >= 0) { const C = proj(f[clip.ball]); items.push([C[2], C, C, [0.27, [235, 110, 30]], true]);
    const S = proj(fl(f[clip.ball])); g.fillStyle = "rgba(0,0,0,0.22)"; g.beginPath(); g.arc(S[0], S[1], 0.27 * L * s, 0, 7); g.fill(); }
  items.sort((a, b) => a[0] - b[0]);
  for (const [, A, B, pc, ball, sprite] of items) {
    if (sprite) { sprite(); continue; }
    const [rf, col] = pc;
    const r = Math.max(1.5, rf * L * s), dx = B[0] - A[0], dy = B[1] - A[1], len = Math.hypot(dx, dy);
    if (ball || len < 0.5) {   // a sphere
      const gr = g.createRadialGradient(A[0] - r * 0.35, A[1] - r * 0.4, r * 0.1, A[0], A[1], r);
      gr.addColorStop(0, rgb(col, 1.35)); gr.addColorStop(0.6, rgb(col, 1)); gr.addColorStop(1, rgb(col, 0.55));
      g.fillStyle = gr; g.beginPath(); g.arc(A[0], A[1], r, 0, 7); g.fill();
      if (ball) { g.strokeStyle = "rgba(40,20,10,0.6)"; g.lineWidth = Math.max(1, r * 0.08);
        g.beginPath(); g.arc(A[0], A[1], r, 0, 7); g.moveTo(A[0] - r, A[1]); g.lineTo(A[0] + r, A[1]); g.stroke(); }
      continue;
    }
    let nx = -dy / len, ny = dx / len;
    if (nx * -0.5 + ny * -0.8 < 0) { nx = -nx; ny = -ny; }        // highlight towards the light (upper left)
    const mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2;
    const gr = g.createLinearGradient(mx - nx * r, my - ny * r, mx + nx * r, my + ny * r);
    gr.addColorStop(0, rgb(col, 0.5)); gr.addColorStop(0.45, rgb(col, 0.95)); gr.addColorStop(0.78, rgb(col, 1.3)); gr.addColorStop(1, rgb(col, 0.85));
    g.strokeStyle = gr; g.lineWidth = 2 * r; g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.stroke();
  }
  g.fillStyle = "#778"; g.fillText("frame " + (Math.floor(t)+1) + "/" + clip.frames.length + "  ·  drag to orbit", 10, cv.height - 10);
}
function follow(){   // solid mode: frame the player, not the whole clip
  if (clip.c0 === undefined) { clip.c0 = clip.c; clip.ext0 = clip.ext; }
  if (clip.L === undefined) clip.L = unitLength();
  const h = clip.names.indexOf("Hips");
  if (!solid || clip.hoop || h < 0) { clip.c = clip.c0; clip.ext = clip.ext0; return; }
  const p = clip.frames[Math.floor(t)][h], L = clip.L;
  const up = p[1] - clip.floor;                                   // how high the hips are
  const want = [p[0], clip.floor + Math.max(3.2 * L, (up + 3.5 * L) / 2 + 0.6 * L), p[2]];
  const ext = Math.max(7 * L, up + 4.5 * L);
  if (!clip.cf) clip.cf = want.slice(), clip.ef = ext;
  for (let k = 0; k < 3; k++) clip.cf[k] += (want[k] - clip.cf[k]) * 0.15;
  clip.ef += (ext - clip.ef) * 0.08;
  clip.c = clip.cf; clip.ext = clip.ef;
}
function draw(){
  const now = performance.now(), dt = (now - last) / 1000; last = now;
  follow();
  if (playing) { t = (t + dt * 30 * +document.getElementById("speed").value) % clip.frames.length; scrub.value = Math.floor(t); }
  g.fillStyle = "#15171c"; g.fillRect(0, 0, cv.width, cv.height);
  const e = clip.ext * 0.8; g.strokeStyle = "#2b2f3a"; g.lineWidth = 1;
  for (let k=-4;k<=4;k++){ const v=k/4*e;
    for (const [a,b] of [[[v,-e],[v,e]],[[-e,v],[e,v]]]){ const A=proj([clip.c[0]+a[0],clip.floor,clip.c[2]+a[1]]), B=proj([clip.c[0]+b[0],clip.floor,clip.c[2]+b[1]]);
      g.beginPath(); g.moveTo(A[0],A[1]); g.lineTo(B[0],B[1]); g.stroke(); } }
  const f = clip.frames[Math.floor(t)], segs = [];
  if (solid) { drawSolid(f); requestAnimationFrame(draw); return; }
  clip.bones.forEach(([i, p, side]) => { const A = proj(f[p]), B = proj(f[i]); segs.push([(A[2]+B[2])/2, A, B, side]); });
  segs.sort((a, b) => a[0] - b[0]);
  g.lineCap = "round";
  for (const [, A, B, side] of segs){ g.strokeStyle = side==1 ? "#4a7dff" : side==2 ? "#ff5050" : "#e6e6e6";
    g.lineWidth = 5; g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.stroke(); }
  const hd = headSprite(f);
  if (hd) hd[1]();
  else if (clip.head >= 0){ const H = proj(f[clip.head]), r = clip.ext * 0.035 * Math.min(cv.width, cv.height) * 0.8 / clip.ext;
    g.strokeStyle = "#e6e6e6"; g.lineWidth = 3; g.beginPath(); g.arc(H[0], H[1] - r*0.2, r, 0, 7); g.stroke(); }
  if (clip.ball >= 0){ const B = proj(f[clip.ball]), r = 0.6 * Math.min(cv.width, cv.height) * 0.8 / clip.ext;
    g.fillStyle = "#ff8c1a"; g.beginPath(); g.arc(B[0], B[1], Math.max(r, 4), 0, 7); g.fill(); }
  g.fillStyle = "#778"; g.fillText("frame " + (Math.floor(t)+1) + "/" + clip.frames.length + "  ·  drag to orbit  ·  left blue, right red", 10, cv.height - 10);
  requestAnimationFrame(draw); }
draw();
</script></body></html>"""


def bake(path):
    joints, frames, _ft = parse(path)
    fingers = ("Thumb", "Index", "Middle", "Ring", "Pinky")
    keep = [i for i, j in enumerate(joints) if j["name"] not in SKIP
            and (not any(f in (j["name"] or "") for f in fingers) or (j["name"] or "").endswith("HandMiddle1"))]
    remap = {old: new for new, old in enumerate(keep)}
    bones = []
    for i in keep:
        p = joints[i]["parent"]
        if p in remap:
            name = joints[i]["name"]
            side = 1 if name.startswith("Left") else 2 if name.startswith("Right") else 0
            bones.append([remap[i], remap[p], side])
    head = next((remap[i] for i in keep if joints[i]["name"] == "Head"), -1)
    ball = next((remap[i] for i in keep if joints[i]["name"] in ("Ball", "Ball_Scale_Translate")), -1)
    names = [joints[i]["name"] or "" for i in keep]
    bones = [b for b in bones if b[0] != ball and "Aux" not in names[b[0]]]   # the ball is drawn on its own
    out = []
    for fr in frames:
        ps = pose(joints, fr)
        out.append([[round(ps[i][k], 2) for k in range(3)] for i in keep])
    return {"name": os.path.basename(path)[:-4], "bones": bones, "head": head, "ball": ball, "names": names, "frames": out}


# Photo heads offered in the page (the game's head atlases: 4 x 2 photos each). Game content:
# the pages stay local.
HEADS = ["KOBE_BRYANT", "LEBRON_JAMES", "DWAYNE_WADE", "DIRK_NOWITZKI", "JASON_KIDD", "SHAQUILLE_ONEAL",
         "KEVIN_DURANT", "STEPHEN_CURRY", "TIM_DUNCAN", "MAGIC_JOHNSON", "LARRY_BIRD", "JULIUS_ERVING",
         "PATRICK_EWING", "SCOTTIE_PIPPEN", "DWIGHT_HOWARD", "CARMELO_ANTHONY", "CHRIS_PAUL", "DERRICK_ROSE",
         "BLAKE_GRIFFIN", "YAO_MING", "BEN_GORDON", "TAYSHAUN_PRINCE", "MASCOT_DAL", "BARACK_OBAMA"]


def heads_data():
    import base64
    import io
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "editor"))
    import player_model as pm
    import textures
    parts, out = pm.Parts(), []
    for who in HEADS:
        try:
            im = textures.to_image(parts.raw("%s_HOME_HEAD_DIF" % who)).convert("RGBA")
        except Exception as e:  # noqa: BLE001
            print("no head for %s: %s" % (who, e))
            continue
        im = im.resize((im.width // 2, im.height // 2))
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=82)
        out.append({"name": who.replace("_", " ").title(), "src": "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()})
    return out


def write(out, clips_json, heads):
    page = PAGE.replace("__HEADS__", json.dumps(heads, separators=(",", ":"))).replace("__DATA__", clips_json)
    open(out, "w", encoding="utf-8").write(page)


def main():
    # python bvh_player_html.py --rewrap PAGE.html [...]: rebuild existing pages with this page
    # code (keeps their baked clips)
    if sys.argv[1] == "--rewrap":
        heads = heads_data()
        for path in sys.argv[2:]:
            text = open(path, encoding="utf-8").read()
            a = text.index("const CLIPS = ") + len("const CLIPS = ")
            b = text.index(";" + chr(10) + "const cv", a)
            write(path, text[a:b], heads)
            print("rewrapped %s" % path)
        return
    out, paths = sys.argv[1], sys.argv[2:]
    clips = [bake(p) for p in sorted(paths)]
    write(out, json.dumps(clips, separators=(",", ":")), heads_data())
    print("wrote %s: %d clips" % (out, len(clips)))


if __name__ == "__main__":
    main()
