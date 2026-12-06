"""The Animations tab: the game's animations out to Blender and a 3D viewer, and back in.

- The clips come from the running game: OpenJam TE writes every clip it can play to
  anim_export.bin when started with NBAJAM_ANIM_EXPORT=all ("Get them from the game..."). The
  file the editor uses is kept in the settings folder (ant/out/anim_export_all.bin).
- View in 3D: a player (any head, jersey, body) doing the chosen clips, on a page that opens in
  the web browser (player_viewer_html.py; three.js is inside the page).
- Open in Blender / Export for Blender: the same player as a .glb (player_gltf.py) - a rigged,
  skinned model, one Blender action per clip. Blender's scene runs at 30 fps, the game's rate,
  so an exported action comes back key for key.
- Put into the game: a clip edited in Blender (File > Export > glTF 2.0, .glb) or any BVH made
  on our skeleton replaces a game clip. The list is kept in anim_replace.json in the game
  folder; anim_replace.bin (bvh_to_anim.py) is written beside each OpenJam exe that plays this
  game - the game folder's own and the TE build's folder (<game>-custom) - and OpenJam TE plays
  it from the next start of the game.

Everything made here is the game's content: keep it on your own computer.
"""
import contextlib
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import paths  # noqa: E402

sys.path.insert(0, paths.ANT_SCRIPTS)

GROUPS = [("All clips", ()), ("Dunks", ("dunk", "alley")), ("Shots and layups", ("shot", "layup")),
          ("Passes", ("pass",)), ("Taunts, celebrations, freestyle", ("taunt", "celeb", "freestyle")),
          ("Rebounds, blocks, steals", ("reb", "block", "steal", "rec")), ("Reactions, shoves", ("react", "shove", "avoid")),
          ("Tip-off and pick-ups", ("tipoff", "pickup", "pivot")), ("Movement and the rest", None)]
BODIES = ["AVERAGE", "RIPPED", "THIN", "FEM", "HULK", "STICKMAN", "ROSWELL"]
BLENDER_SETUP = r'''
import bpy, sys
glb = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 30          # the game's rate: an exported action comes back key for key
bpy.ops.import_scene.gltf(filepath=glb)
arm = next((o for o in scene.objects if o.type == "ARMATURE"), None)
acts = [a for a in bpy.data.actions]
if arm and acts:
    arm.animation_data_create()
    arm.animation_data.action = acts[0]
    a, b = acts[0].frame_range
    scene.frame_start, scene.frame_end = int(a), int(b)
bpy.ops.mesh.primitive_plane_add(size=60)
bpy.context.object.name = "Floor"
light = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
light.data.energy = 3.0
light.rotation_euler = (0.6, 0.2, 0.5)
scene.collection.objects.link(light)
cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
cam.location = (20.0, -26.0, 12.0)
cam.rotation_euler = (1.3, 0.0, 0.66)
scene.collection.objects.link(cam)
scene.camera = cam
if arm:
    for o in bpy.context.selected_objects:
        o.select_set(False)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm


def view():
    for area in bpy.context.window.screen.areas:
        if area.type == "VIEW_3D":
            for sp in area.spaces:
                if sp.type == "VIEW_3D":
                    sp.shading.type = "MATERIAL"
                    sp.overlay.show_floor = False
            with bpy.context.temp_override(area=area, region=area.regions[-1]):
                bpy.ops.view3d.view_all(center=False)
    bpy.ops.screen.animation_play()
    return None


bpy.app.timers.register(view, first_interval=1.0)
'''


def short(text):
    """Paths in a message as their file names."""
    return re.sub(r"[A-Za-z]:[\\/](?:[^\\/\n]*[\\/])+", "", text)


def find_blender():
    """The newest Blender installed in the usual place, or one on PATH; '' if none."""
    found = []
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        found += glob.glob(os.path.join(base, "Blender Foundation", "Blender*", "blender.exe"))
    found.sort(key=lambda p: [int(x) if x.isdigit() else 0 for x in os.path.basename(os.path.dirname(p)).replace("Blender", "").strip().split(".")])
    if found:
        return found[-1]
    return shutil.which("blender") or ""


def game_exe_dirs(root):
    """The folders with an OpenJam exe that plays this game: the game's own, and the TE build's."""
    out = []
    for d in (root, root.rstrip("\\/") + "-custom"):
        if os.path.exists(os.path.join(d, "nbajam_ofe.exe")):
            out.append(d)
    return out


class AnimationsTab:
    def __init__(self, app, tab):
        self.app = app
        self.ab = self.af = None
        self.names = []          # player-rig clips in the export file
        self.jerseys = []
        self.busy = False
        app.nb.add(tab, text="Animations")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.src_label = ttk.Label(top, text="Clips: not loaded yet")
        self.src_label.pack(side="left")
        ttk.Button(top, text="Get them from the game...", command=self.get_from_game).pack(side="right")
        ttk.Button(top, text="Use an export file...", command=self.pick_export).pack(side="right", padx=6)

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True, pady=(6, 0))
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.group = ttk.Combobox(left, state="readonly", values=[g for g, _ in GROUPS], width=34)
        self.group.current(0)
        self.group.pack(fill="x")
        self.group.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.fill())
        ttk.Entry(left, textvariable=self.search).pack(fill="x", pady=4)
        self.clips = tk.Listbox(left, width=44, selectmode="extended", exportselection=False)
        self.clips.pack(fill="y", expand=True)
        self.count = ttk.Label(left, text="", foreground="#888")
        self.count.pack(anchor="w")

        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=12)
        who = ttk.LabelFrame(right, text="Who plays them", padding=8)
        who.pack(fill="x")
        self.player = self._combo(who, "Player (head)", 0, 36)
        self.player.bind("<<ComboboxSelected>>", lambda e: self.guess_jersey())
        self.jersey = self._combo(who, "Jersey", 1, 36)
        self.body = self._combo(who, "Body", 2, 16)
        self.body["values"] = BODIES
        self.body.set("AVERAGE")

        out = ttk.LabelFrame(right, text="See them, and take them to Blender", padding=8)
        out.pack(fill="x", pady=8)
        row = ttk.Frame(out)
        row.pack(fill="x")
        ttk.Button(row, text="View in 3D", command=self.view_3d).pack(side="left")
        ttk.Button(row, text="Open in Blender", command=self.open_blender).pack(side="left", padx=6)
        ttk.Button(row, text="Export for Blender (.glb)...", command=self.export_glb).pack(side="left")
        ttk.Button(row, text="Export as BVH...", command=self.export_bvh).pack(side="left", padx=6)
        ttk.Label(out, text="Pick one or more clips (Ctrl / Shift click). Blender gets a rigged player with "
                  "one action per clip.", foreground="#888").pack(anchor="w", pady=(6, 0))

        back = ttk.LabelFrame(right, text="Put into the game", padding=8)
        back.pack(fill="both", expand=True)
        ttk.Label(back, text="In Blender: change the action, then File > Export > glTF 2.0 (.glb). Here: pick the "
                  "game clip it should replace, then Replace.", foreground="#888", wraplength=900,
                  justify="left").pack(anchor="w")
        row = ttk.Frame(back)
        row.pack(fill="x", pady=6)
        ttk.Button(row, text="Replace the selected clip with...", command=self.replace).pack(side="left")
        self.loop = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="repeat a shorter clip (don't stretch it)", variable=self.loop).pack(side="left", padx=8)
        self.repl = ttk.Treeview(back, columns=("from",), height=6)
        self.repl.heading("#0", text="Game clip")
        self.repl.heading("from", text="Plays instead")
        self.repl.column("#0", width=260)
        self.repl.column("from", width=380)
        self.repl.pack(fill="both", expand=True)
        row = ttk.Frame(back)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Remove", command=self.remove).pack(side="left")
        ttk.Button(row, text="Remove all", command=lambda: self.remove(everything=True)).pack(side="left", padx=6)
        self.where = ttk.Label(row, text="", foreground="#888")
        self.where.pack(side="left", padx=8)
        self.msg = ttk.Label(right, text="", foreground="#3a6")
        self.msg.pack(anchor="w", pady=(6, 0))
        self.loaded = False
        tab.bind("<Visibility>", lambda e: self.load())

    def _combo(self, parent, label, row, width):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        cb = ttk.Combobox(parent, width=width, height=24)
        cb.grid(row=row, column=1, sticky="w", padx=6, pady=2)
        return cb

    # ------------------------------------------------------------------ loading
    def root(self):
        return paths.GAME_ROOT

    def export_file(self):
        return os.path.join(paths.ANT_OUT, "anim_export_all.bin")

    def load(self, force=False):
        if self.loaded and not force:
            return
        self.loaded = True
        try:
            import anim_to_bvh
            import common
            import player_model
            from antfile import AntFile
            self.ab = anim_to_bvh
            self.af = AntFile(common.F)
            self.layouts = anim_to_bvh.clip_layouts(self.af)
            parts = player_model.Parts()
            names = parts.names()
        except Exception as ex:   # shown in the tab
            self.src_label.config(text="Animations unavailable: %s" % ex)
            return
        self.player["values"] = sorted(n[:-len("_HEAD_DIF")] for n in names if n.endswith("_HEAD_DIF"))
        jerseys = sorted(n[:-len("_JERSEY_CM")] for n in names if n.endswith("_JERSEY_CM"))
        teams = sorted(n for n in names if n.endswith("_CM") and ("_CURRENT_" in n or "_RETRO_" in n))
        self.jerseys = jerseys + teams
        self.jersey["values"] = self.jerseys
        self.part_names = set(names)
        if not self.player.get():
            self.player.set("KOBE_BRYANT_HOME" if "KOBE_BRYANT_HOME_HEAD_DIF" in names else self.player["values"][0])
            self.guess_jersey()
        self.read_export()
        self.show_replacements()

    def read_export(self):
        f = self.export_file()
        self.names = []
        if os.path.exists(f):
            ids = set()
            for aid, *_rest in self.ab.clips(f):
                ids.add(aid)
            self.names = sorted(self.layouts[i][0] for i in ids
                                if i in self.layouts and self.layouts[i][1] and self.layouts[i][1][0] == self.ab.RIG)
            self.src_label.config(text="Clips from the game: %d" % len(self.names))
        else:
            self.src_label.config(text="No clips yet: Get them from the game (once), or Use an export file.")
        self.fill()

    def fill(self):
        g = GROUPS[max(0, self.group.current())][1]
        known = tuple(p for _n, ps in GROUPS if ps for p in ps)
        s = self.search.get().lower().strip()
        out = []
        for n in self.names:
            head = n.split("_")[0]
            if g is None and head in known:
                continue
            if g and head not in g:
                continue
            if s and s not in n.lower():
                continue
            out.append(n)
        self.clips.delete(0, "end")
        for n in out:
            self.clips.insert("end", n)
        self.count.config(text="%d clip(s)" % len(out))

    def guess_jersey(self):
        p = self.player.get()
        side = "AWAY" if p.endswith("_AWAY") else "HOME"
        last = p.rsplit("_", 1)[0].split("_")[-1] if "_" in p else p
        for cand in ("%s_%s" % (last, side), "%s_HOME" % last):
            if cand in self.jerseys:
                self.jersey.set(cand)
                return
        if not self.jersey.get() and self.jerseys:
            self.jersey.set(next((j for j in self.jerseys if j.endswith("_CURRENT_HOME_CM")), self.jerseys[0]))

    def chosen(self):
        names = [self.clips.get(i) for i in self.clips.curselection()]
        if not names:
            messagebox.showinfo("Animations", "Pick one or more clips in the list first.")
        return names

    # ------------------------------------------------------------------ work
    def run(self, label, work, done=None):
        """work() in a thread, its printing shown as the status; done(result) after, on the UI thread."""
        if self.busy:
            return
        self.busy = True
        self.msg.config(text=label + "...", foreground="#888")
        result = {}

        def go():
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    result["value"] = work()
            except BaseException as ex:   # SystemExit from the scripts too
                result["error"] = str(ex) or type(ex).__name__
            result["out"] = buf.getvalue().strip().splitlines()

        t = threading.Thread(target=go, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                self.app.after(100, poll)
                return
            self.busy = False
            if "error" in result:
                self.msg.config(text="%s: %s" % (label, result["error"]), foreground="#c33")
                return
            self.msg.config(text=short((result["out"] or [label + ": done"])[-1]), foreground="#3a6")
            if done:
                done(result.get("value"))
        poll()

    def glb_args(self, out, names):
        p = self.player.get().strip()
        side = "AWAY" if p.endswith("_AWAY") else "HOME"
        args = [out, "--player", p[:-len("_" + side)] if p.endswith("_" + side) else p, "--side", side,
                "--body", self.body.get() or "AVERAGE", "--export", self.export_file(), "--clips", *names]
        if self.jersey.get():
            args += ["--jersey", self.jersey.get()]
        return args

    def make_glb(self, out, names):
        import player_gltf
        player_gltf.main(self.glb_args(out, names))
        return out

    def view_3d(self):
        names = self.chosen()
        if not names:
            return
        tmp = tempfile.mkdtemp(prefix="openjamte_view_")
        page = os.path.join(tmp, "player.html")

        def work():
            import player_viewer_html
            self.make_glb(os.path.join(tmp, "player.glb"), names)
            player_viewer_html.main([os.path.join(tmp, "player.glb"), page])
            return page
        self.run("Making the 3D view", work, lambda p: webbrowser.open("file:///" + p.replace("\\", "/")))

    def open_blender(self):
        names = self.chosen()
        if not names:
            return
        blender = find_blender()
        if not blender:
            messagebox.showinfo("Animations", "Blender isn't installed (blender.org). Export for Blender "
                                "makes the .glb to open in it yourself.")
            return
        tmp = tempfile.mkdtemp(prefix="openjamte_blender_")
        glb = os.path.join(tmp, "%s.glb" % (names[0] if len(names) == 1 else "openjamte_clips"))
        script = os.path.join(tmp, "setup.py")
        open(script, "w", encoding="utf-8").write(BLENDER_SETUP)

        def done(_):
            subprocess.Popen([blender, "--python", script, "--", glb])
            self.msg.config(text="Opening Blender: %s" % os.path.basename(glb), foreground="#3a6")
        self.run("Making the player for Blender", lambda: self.make_glb(glb, names), done)

    def export_glb(self):
        names = self.chosen()
        if not names:
            return
        out = filedialog.asksaveasfilename(title="Export for Blender", defaultextension=".glb",
                                           initialfile=(names[0] if len(names) == 1 else "clips") + ".glb",
                                           filetypes=[("glTF binary", "*.glb")])
        if out:
            self.run("Exporting", lambda: self.make_glb(out, names))

    def export_bvh(self):
        names = self.chosen()
        if not names:
            return
        out = filedialog.askdirectory(title="Folder for the BVH files")
        if not out:
            return

        def work():
            ab = self.ab
            rigs = ab.load_rigs(self.af)
            want = set(names)
            latest = {}
            for aid, _p, _k, _r, _v, frames in ab.clips(self.export_file()):
                name, layout = self.layouts.get(aid, (None, None))
                if name in want and layout:
                    latest[name] = (layout, frames)
            for name, (layout, frames) in latest.items():
                joints, t_def, q_def, rot, vec = rigs[layout[0]]
                filled, _ = ab.merge(frames, layout, q_def, rot, vec, t_def)
                ab.write_bvh(os.path.join(out, name + ".bvh"), joints, t_def, q_def, rot, vec, filled, 30.0)
            print("wrote %d BVH file(s) to %s" % (len(latest), out))
        self.run("Exporting BVH", work)

    # ------------------------------------------------------------------ back in
    def list_file(self):
        return os.path.join(self.root(), "anim_replace.json")

    def replacements(self):
        try:
            return json.load(open(self.list_file(), encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def show_replacements(self):
        self.repl.delete(*self.repl.get_children())
        r = self.replacements()
        for target, src in sorted(r.items()):
            self.repl.insert("", "end", text=target, values=(src["file"] + ("  (repeated)" if src.get("loop") else ""),))
        dirs = game_exe_dirs(self.root())
        self.where.config(text=("plays in: " + ", ".join(os.path.basename(d) for d in dirs)) if r else "")

    def replace(self):
        sel = [self.clips.get(i) for i in self.clips.curselection()]
        if len(sel) != 1:
            messagebox.showinfo("Animations", "Pick the one game clip to replace in the list first.")
            return
        target = sel[0]
        src = filedialog.askopenfilename(title="Plays instead of %s" % target,
                                         filetypes=[("Blender glTF or BVH", "*.glb *.bvh"), ("All files", "*.*")])
        if src:
            self.replace_with(target, src)

    def replace_with(self, target, src, anim=None):
        """target plays src (.glb: its animation called target, or anim, or its first; .bvh)."""
        if src.lower().endswith(".glb") and anim is None:
            import bvh_to_anim
            names = bvh_to_anim.glb_names(src)
            anim = target if target in names else (names[0] if names else None)
        keep = os.path.join(self.root(), "anim_mods")
        os.makedirs(keep, exist_ok=True)
        copy = os.path.join(keep, os.path.basename(src))
        if os.path.abspath(copy) != os.path.abspath(src):
            shutil.copy2(src, copy)
        r = self.replacements()
        r[target] = {"file": os.path.basename(src), "anim": anim, "loop": bool(self.loop.get())}
        self.write(r, "Replacing %s" % target)

    def remove(self, everything=False):
        r = self.replacements()
        if everything:
            r = {}
        else:
            for item in self.repl.selection():
                r.pop(self.repl.item(item, "text"), None)
        self.write(r, "Updating the replacements")

    def write(self, r, label):
        root = self.root()

        def work():
            import bvh_to_anim
            json.dump(r, open(self.list_file(), "w", encoding="utf-8"), indent=1)
            dirs = game_exe_dirs(root)
            if not r:
                for d in dirs:
                    f = os.path.join(d, "anim_replace.bin")
                    if os.path.exists(f):
                        os.remove(f)
                print("No replacements: the game plays its own clips.")
                return
            parts = []
            for target, src in r.items():
                path = os.path.join(root, "anim_mods", src["file"])
                if src.get("anim"):
                    path += "#" + src["anim"]
                parts.append((target, path, src.get("loop")))
            tmp = os.path.join(tempfile.mkdtemp(), "anim_replace.bin")
            # one bin for all; --loop is per run, so looped ones are written in a second run and joined
            plain = ["%s=%s" % (t, p) for t, p, lp in parts if not lp]
            looped = ["%s=%s" % (t, p) for t, p, lp in parts if lp]
            data = b""
            for group, extra in ((plain, []), (looped, ["--loop"])):
                if group:
                    bvh_to_anim.main([tmp] + group + extra)
                    data += open(tmp, "rb").read()
            for d in dirs:
                open(os.path.join(d, "anim_replace.bin"), "wb").write(data)
            print("%d clip(s) replaced. OpenJam TE plays them from the next start of the game." % len(r))
        self.run(label, work, lambda _: self.show_replacements())

    # ------------------------------------------------------------------ getting the clips
    def pick_export(self):
        f = filedialog.askopenfilename(title="anim_export.bin from the game", filetypes=[("Clip export", "*.bin")])
        if f:
            self.use_export(f)

    def use_export(self, f):
        os.makedirs(paths.ANT_OUT, exist_ok=True)
        if os.path.abspath(f) != os.path.abspath(self.export_file()):
            shutil.copy2(f, self.export_file())
        self.read_export()

    def get_from_game(self):
        dirs = [d for d in game_exe_dirs(self.root()) if d.endswith("-custom")] or game_exe_dirs(self.root())
        if not dirs:
            messagebox.showinfo("Animations", "No OpenJam exe found beside the game.")
            return
        exe_dir = dirs[0]
        if not messagebox.askokcancel("Animations", "The game starts with clip export on.\n\n"
                                      "Start any match and play for a few seconds: OpenJam TE then writes every "
                                      "clip it has to anim_export.bin. Close the game after that and the clips "
                                      "load here.\n\nOnly needed once."):
            return
        env = dict(os.environ, NBAJAM_ANIM_EXPORT="all")
        args = [os.path.join(exe_dir, "nbajam_ofe.exe"), '--game_data_root=%s' % self.root()]
        saves = os.path.join(self.root(), "saves", "base")
        if os.path.isdir(saves):
            args.append('--user_data_root=%s' % saves)
        proc = subprocess.Popen(args, cwd=exe_dir, env=env)
        out = os.path.join(exe_dir, "anim_export.bin")

        def wait():
            if proc.poll() is None:
                self.app.after(1000, wait)
                return
            if os.path.exists(out):
                self.use_export(out)
            else:
                self.msg.config(text="The game wrote no clips (anim_export.bin): start a match next time.", foreground="#c33")
        self.app.after(1000, wait)
