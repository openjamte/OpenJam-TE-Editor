"""Bake a player .glb (player_gltf.py) into one self-contained WebGL viewer page: three.js,
its glTF loader and orbit controls, and the model are all inside the HTML, so it works offline.

    python player_viewer_html.py MODEL.glb OUT.html [--three PATH_TO/node_modules/three]

The photo head is drawn as a sprite that always faces the camera (as in the game), centred
where the head quad sits on the Head bone; the ball follows Ball_Scale_Translate.
The page holds the game's content: keep it local.
"""
import argparse
import base64
import os
import sys

# three.js (MIT): the files the page needs, kept in ant/viewer/three (in the exe too)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import paths  # noqa: E402
DEFAULT_THREE = os.path.join(paths.CODE_ROOT, "ant", "viewer", "three")

PAGE = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>NBA JAM OFE player viewer</title>
<style>
 body{margin:0;background:#15171c;color:#ddd;font:14px system-ui,sans-serif;overflow:hidden}
 #bar{position:fixed;top:0;left:0;right:0;display:flex;gap:10px;align-items:center;padding:8px 10px;background:#1d2027cc;z-index:2;flex-wrap:wrap}
 select,button{background:#2a2e38;color:#ddd;border:1px solid #444;border-radius:4px;padding:4px 8px}
 #scrub{flex:1;min-width:150px} #msg{color:#99a;font-size:12px}
</style>
<script type="importmap">{"imports":{"three":"data:text/javascript;base64,__THREE__",
 "three/addons/loaders/GLTFLoader.js":"data:text/javascript;base64,__GLTF__",
 "three/addons/utils/BufferGeometryUtils.js":"data:text/javascript;base64,__BGU__",
 "three/addons/controls/OrbitControls.js":"data:text/javascript;base64,__ORBIT__"}}</script>
</head><body>
<div id="bar"><select id="clip"></select><button id="play">Pause</button>
<input id="scrub" type="range" min="0" max="1000" value="0">
<select id="speed"><option>0.25</option><option>0.5</option><option selected>1</option><option>2</option></select>
<select id="cam" title="camera"><option value="follow">Follow camera</option><option value="free">Free camera (WASD, Q/E, Shift)</option><option value="fp">First person</option></select><span id="msg">loading...</span></div>
<script type="module">
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
const msg = document.getElementById("msg");
try {
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(devicePixelRatio); renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);
const scene = new THREE.Scene(); scene.background = new THREE.Color(0x15171c);
const camera = new THREE.PerspectiveCamera(40, innerWidth / innerHeight, 0.1, 2000);
camera.position.set(26, 14, 26);
const controls = new OrbitControls(camera, renderer.domElement); controls.target.set(0, 7, 0);
scene.add(new THREE.HemisphereLight(0xffffff, 0x404040, 1.6));
const sun = new THREE.DirectionalLight(0xffffff, 2.2); sun.position.set(20, 40, 15); sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, { left: -30, right: 30, top: 30, bottom: -30, near: 1, far: 120 });
scene.add(sun); scene.add(sun.target);
const floor = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.MeshStandardMaterial({ color: 0xb5895a, roughness: 0.8 }));
floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
const grid = new THREE.GridHelper(400, 100, 0x6b4f33, 0x8a6a48); grid.position.y = 0.01; scene.add(grid);

const bytes = Uint8Array.from(atob("__GLB__"), c => c.charCodeAt(0));
new GLTFLoader().parse(bytes.buffer, "", gltf => {
  const root = gltf.scene; scene.add(root);
  let head = null, ball = null, headBone = null;
  root.traverse(o => {
    if (o.isMesh) { o.castShadow = true; o.frustumCulled = false; if (o.name.includes("HEAD")) head = o; }
    if (o.isBone || o.type === "Bone" || o.type === "Object3D") { if (o.name === "Head") headBone = o; if (o.name === "Ball_Scale_Translate") ball = o; }
  });
  // the photo head: a camera-facing sprite where the quad sits on the Head bone
  let sprite = null;
  if (head && headBone) {
    head.visible = false;
    const tex = head.material.map.clone(); tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true }));
    sprite.scale.set(3.5, 3.5, 1); scene.add(sprite);
    // at rest the body faces +z (right +x): express those in the Head bone's frame once
    root.updateMatrixWorld(true);
    const inv = new THREE.Matrix3().setFromMatrix4(headBone.matrixWorld).invert();
    sprite.userData.fwd = new THREE.Vector3(0, 0, 1).applyMatrix3(inv).normalize();
    sprite.userData.right = new THREE.Vector3(1, 0, 0).applyMatrix3(inv).normalize();
    sprite.userData.eye = new THREE.Vector3(0, 1.4, 1.2).applyMatrix3(inv);   // between the eyes, a little in front
    // the quad's coordinates are offsets from the head in rest-pose (world-aligned) axes:
    // y up, z forward. Undo the bone's rest rotation to get its centre in the bone's frame.
    head.geometry.computeBoundingBox();
    // viewer-only placement: by the data the chin lands ~0.7 above the top of the neck mesh
    const ctr = head.geometry.boundingBox.getCenter(new THREE.Vector3());
    sprite.userData.toward = ctr.z;   // the quad sits this far in front of the head: towards the viewer, as a billboard
    ctr.z = 0; ctr.y -= 0.3;
    sprite.userData.centre = ctr.applyMatrix3(inv);
  }
  const ballMesh = new THREE.Mesh(new THREE.SphereGeometry(0.5, 32, 16), new THREE.MeshStandardMaterial({ color: 0xe8661c, roughness: 0.6 }));
  ballMesh.castShadow = true; scene.add(ballMesh); ballMesh.visible = !!ball;
  const mixer = new THREE.AnimationMixer(root), sel = document.getElementById("clip");
  gltf.animations.forEach((c, i) => sel.add(new Option(c.name + " (" + Math.round(c.duration * 30 + 1) + ")", i)));
  let action = null, playing = true;
  function pick(i) { if (action) action.stop(); if (!gltf.animations.length) return;
    action = mixer.clipAction(gltf.animations[i]); action.play(); action.paused = !playing; }
  sel.onchange = () => pick(+sel.value); pick(0);
  document.getElementById("play").onclick = e => { playing = !playing; if (action) action.paused = !playing; e.target.textContent = playing ? "Pause" : "Play"; };
  const scrub = document.getElementById("scrub");
  scrub.oninput = () => { if (!action) return; playing = false; action.paused = true; document.getElementById("play").textContent = "Play";
    action.time = scrub.value / 1000 * action.getClip().duration; mixer.update(0); };
  msg.textContent = gltf.animations.length + " animations · drag to orbit, scroll to zoom";
  const clock = new THREE.Clock(), v = new THREE.Vector3(), hips = root.getObjectByName("Hips"); let started = false;
  let camMode = "follow"; const keys = new Set();
  const camSel = document.getElementById("cam");
  camSel.onchange = () => { const was = camMode; camMode = camSel.value; controls.enabled = camMode !== "fp";
    if (was === "fp") { controls.target.copy(v); camera.position.copy(v).add(new THREE.Vector3(13, 3, 13)); }
    camSel.blur(); };
  addEventListener("keydown", e => keys.add(e.key.toLowerCase()));
  addEventListener("keyup", e => keys.delete(e.key.toLowerCase()));
  addEventListener("blur", () => keys.clear());
  function tick() {
    const dt = clock.getDelta();
    if (action && playing) { mixer.update(dt * +document.getElementById("speed").value); scrub.value = 1000 * action.time / action.getClip().duration; }
    root.updateMatrixWorld(true);
    if (sprite) {
      sprite.position.copy(sprite.userData.centre).applyMatrix4(headBone.matrixWorld);
      // pushed towards the camera, so the flat head is drawn in front of the neck and shoulders
      sprite.position.add(camera.position.clone().sub(sprite.position).normalize().multiplyScalar(sprite.userData.toward));
      // pick the atlas photo by where the camera is, seen from the head:
      // front (smiling), three-quarter either side (mirrored for one), or the back of the head
      const c = camera.position.clone().applyMatrix4(new THREE.Matrix4().copy(headBone.matrixWorld).invert());
      const ang = Math.atan2(c.dot(sprite.userData.right), c.dot(sprite.userData.fwd)) * 180 / Math.PI, t = sprite.material.map;
      let col = 2, row = 0, mirror = false;
      if (Math.abs(ang) > 125) { col = 2; row = 1; } else if (Math.abs(ang) > 55) { col = 1; row = 1; mirror = ang > 0; }
      // glTF images are stored unflipped while sprites expect flipped ones: flip v as well
      t.repeat.set(mirror ? -0.25 : 0.25, -0.5); t.offset.set((col + (mirror ? 1 : 0)) / 4, (row + 1) / 2);
    }
    if (ball) { ball.getWorldPosition(ballMesh.position); }
    if (hips) {
      hips.getWorldPosition(v);
      const want = new THREE.Vector3(v.x, Math.max(5.5, v.y * 0.85 + 1.5), v.z);
      if (!started) { started = true; controls.target.copy(want); camera.position.copy(want).add(new THREE.Vector3(13, 3, 13)); }
      if (camMode === "follow") {
        const d = want.sub(controls.target).multiplyScalar(1 - Math.exp(-dt * 10));
        controls.target.add(d); camera.position.add(d);
      }
      sun.position.set(v.x + 20, 40, v.z + 15); sun.target.position.set(v.x, 0, v.z);
    }
    if (camMode === "free") {            // fly: move the camera and what it orbits together
      const f = controls.target.clone().sub(camera.position).normalize(), r = f.clone().cross(camera.up).normalize();
      const m = new THREE.Vector3(), sp = (keys.has("shift") ? 60 : 20) * dt;
      if (keys.has("w")) m.add(f); if (keys.has("s")) m.sub(f); if (keys.has("d")) m.add(r); if (keys.has("a")) m.sub(r);
      if (keys.has("e")) m.y += 1; if (keys.has("q")) m.y -= 1;
      if (m.lengthSq()) { m.normalize().multiplyScalar(sp); camera.position.add(m); controls.target.add(m); }
    }
    if (camMode === "fp" && sprite) {    // first person: from between the eyes, looking where the head looks
      const eye = sprite.userData.eye.clone().applyMatrix4(headBone.matrixWorld);
      const dir = sprite.userData.fwd.clone().transformDirection(headBone.matrixWorld);
      camera.position.copy(eye); camera.lookAt(eye.clone().add(dir));
      sprite.visible = false;
    } else {
      if (sprite) sprite.visible = true;
      controls.update();
    }
    renderer.render(scene, camera); requestAnimationFrame(tick);
  }
  tick();
}, e => { msg.textContent = "could not load the model: " + e; });
addEventListener("resize", () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
} catch (e) { msg.textContent = "WebGL is not available here: " + e.message; }
</script></body></html>"""


def b64(path, fix=None):
    s = open(path, encoding="utf-8").read()
    if fix:
        s = fix(s)
    return base64.b64encode(s.encode("utf-8")).decode()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("glb")
    ap.add_argument("out")
    ap.add_argument("--three", default=DEFAULT_THREE)
    a = ap.parse_args(argv)
    t = a.three
    page = (PAGE
            .replace("__THREE__", b64(os.path.join(t, "build", "three.module.min.js")))
            .replace("__GLTF__", b64(os.path.join(t, "examples", "jsm", "loaders", "GLTFLoader.js"),
                                     lambda s: s.replace("'../utils/BufferGeometryUtils.js'",
                                                         "'three/addons/utils/BufferGeometryUtils.js'")))
            .replace("__BGU__", b64(os.path.join(t, "examples", "jsm", "utils", "BufferGeometryUtils.js")))
            .replace("__ORBIT__", b64(os.path.join(t, "examples", "jsm", "controls", "OrbitControls.js")))
            .replace("__GLB__", base64.b64encode(open(a.glb, "rb").read()).decode()))
    open(a.out, "w", encoding="utf-8").write(page)
    print("wrote %s (%.1f MB)" % (a.out, os.path.getsize(a.out) / 1e6))


if __name__ == "__main__":
    main()
