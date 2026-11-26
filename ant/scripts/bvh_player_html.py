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
<div id="bar"><select id="clip"></select><button id="play">Pause</button>
<input id="scrub" type="range" min="0" value="0">
<select id="speed"><option>0.25</option><option>0.5</option><option selected>1</option><option>2</option></select>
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
function pick(i){ clip = CLIPS[i]; t = 0; scrub.max = clip.frames.length - 1;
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
function draw(){
  const now = performance.now(), dt = (now - last) / 1000; last = now;
  if (playing) { t = (t + dt * 30 * +document.getElementById("speed").value) % clip.frames.length; scrub.value = Math.floor(t); }
  g.fillStyle = "#15171c"; g.fillRect(0, 0, cv.width, cv.height);
  const e = clip.ext * 0.8; g.strokeStyle = "#2b2f3a"; g.lineWidth = 1;
  for (let k=-4;k<=4;k++){ const v=k/4*e;
    for (const [a,b] of [[[v,-e],[v,e]],[[-e,v],[e,v]]]){ const A=proj([clip.c[0]+a[0],clip.floor,clip.c[2]+a[1]]), B=proj([clip.c[0]+b[0],clip.floor,clip.c[2]+b[1]]);
      g.beginPath(); g.moveTo(A[0],A[1]); g.lineTo(B[0],B[1]); g.stroke(); } }
  const f = clip.frames[Math.floor(t)], segs = [];
  clip.bones.forEach(([i, p, side]) => { const A = proj(f[p]), B = proj(f[i]); segs.push([(A[2]+B[2])/2, A, B, side]); });
  segs.sort((a, b) => a[0] - b[0]);
  g.lineCap = "round";
  for (const [, A, B, side] of segs){ g.strokeStyle = side==1 ? "#4a7dff" : side==2 ? "#ff5050" : "#e6e6e6";
    g.lineWidth = 5; g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.stroke(); }
  if (clip.head >= 0){ const H = proj(f[clip.head]), r = clip.ext * 0.035 * Math.min(cv.width, cv.height) * 0.8 / clip.ext;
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
            and not any(f in j["name"] for f in fingers)]
    remap = {old: new for new, old in enumerate(keep)}
    bones = []
    for i in keep:
        p = joints[i]["parent"]
        if p in remap:
            name = joints[i]["name"]
            side = 1 if name.startswith("Left") else 2 if name.startswith("Right") else 0
            bones.append([remap[i], remap[p], side])
    head = next((remap[i] for i in keep if joints[i]["name"] == "Head"), -1)
    ball = next((remap[i] for i in keep if joints[i]["name"] == "Ball"), -1)
    bones = [b for b in bones if b[0] != ball]   # the ball is a dot, not a bone from the rim
    out = []
    for fr in frames:
        ps = pose(joints, fr)
        out.append([[round(ps[i][k], 2) for k in range(3)] for i in keep])
    return {"name": os.path.basename(path)[:-4], "bones": bones, "head": head, "ball": ball, "frames": out}


def main():
    out, paths = sys.argv[1], sys.argv[2:]
    clips = [bake(p) for p in sorted(paths)]
    open(out, "w", encoding="utf-8").write(PAGE.replace("__DATA__", json.dumps(clips, separators=(",", ":"))))
    print("wrote %s: %d clips" % (out, len(clips)))


if __name__ == "__main__":
    main()
