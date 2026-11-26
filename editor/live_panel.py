"""Live tweaks: change the running game's memory while a match is on (OpenJam on Windows).

Opened from the editor's "Live..." button. Nothing here touches files: everything is undone by
quitting the game, and most of it by the next match (players are rebuilt at match start).
"""
import math
import random
import struct
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import live

TITLE = "Live tweaks"


class LivePanel(tk.Toplevel):
    def __init__(self, app, game_root):
        super().__init__(app)
        self.title(TITLE)
        self.geometry("620x620")
        self.game_root = game_root
        self.g = self.la = None
        self.players = []          # [(name, obj, original head)]
        self.anim = None           # thread
        self.anim_stop = threading.Event()
        self.busy = False

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        self.state = ttk.Label(top, text="Start a match in the game, then press Find players.", wraplength=440)
        self.state.pack(side="left", fill="x", expand=True)
        self.find_btn = ttk.Button(top, text="Find players", command=self.refresh)
        self.find_btn.pack(side="right")

        lf = ttk.LabelFrame(self, text="Players on court (select some, or none for everyone)", padding=6)
        lf.pack(fill="both", expand=True, padx=8)
        self.tree = ttk.Treeview(lf, columns=("head",), show="tree headings", height=8, selectmode="extended")
        self.tree.heading("#0", text="Player")
        self.tree.heading("head", text="Head size")
        self.tree.column("head", width=90, anchor="e")
        self.tree.pack(fill="both", expand=True)

        hf = ttk.LabelFrame(self, text="Head size (changes on screen immediately)", padding=6)
        hf.pack(fill="x", padx=8, pady=6)
        self.head = tk.DoubleVar(value=1.0)
        self.head_lbl = ttk.Label(hf, text="1.00", width=5)
        ttk.Scale(hf, from_=0.05, to=6.0, variable=self.head, command=self.on_head).pack(
            side="left", fill="x", expand=True)
        self.head_lbl.pack(side="left", padx=6)
        ttk.Button(hf, text="Reset", command=self.reset_heads).pack(side="left")

        af = ttk.LabelFrame(self, text="Animate head size", padding=6)
        af.pack(fill="x", padx=8)
        row = ttk.Frame(af)
        row.pack(fill="x")
        ttk.Label(row, text="Style").pack(side="left")
        self.mode = ttk.Combobox(row, state="readonly", width=22, values=[
            "Pulse (all together)", "Wave (one after another)", "Wobble (random)", "Grow and pop"])
        self.mode.current(0)
        self.mode.pack(side="left", padx=6)
        self.vmin, self.vmax, self.speed = tk.DoubleVar(value=0.4), tk.DoubleVar(value=3.0), tk.DoubleVar(value=1.0)
        for label, var, w in (("from", self.vmin, 5), ("to", self.vmax, 5), ("cycles/s", self.speed, 5)):
            ttk.Label(row, text=label).pack(side="left", padx=(8, 2))
            ttk.Spinbox(row, textvariable=var, from_=0.05, to=20, increment=0.1, width=w).pack(side="left")
        row2 = ttk.Frame(af)
        row2.pack(fill="x", pady=(6, 0))
        self.anim_btn = ttk.Button(row2, text="Start", command=self.toggle_anim)
        self.anim_btn.pack(side="left")
        ttk.Label(row2, text="Stopping puts the heads back.").pack(side="left", padx=8)

        bf = ttk.LabelFrame(self, text="Big Head mode multiplier (from the next match)", padding=6)
        bf.pack(fill="x", padx=8, pady=6)
        self.mult = tk.DoubleVar(value=1.6)
        ttk.Spinbox(bf, textvariable=self.mult, from_=0.1, to=10, increment=0.1, width=6).pack(side="left")
        ttk.Button(bf, text="Set", command=self.set_mult).pack(side="left", padx=6)
        ttk.Label(bf, text="Stock 1.6. Used when a match starts with the Big Head cheat on.",
                  wraplength=360).pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self.close)

    # ----------------------------------------------------------------- game
    def run(self, label, work, done):
        if self.busy:
            return
        self.busy = True
        self.find_btn.config(state="disabled")
        self.state.config(text=label)
        box = {}

        def worker():
            try:
                box["ok"] = work()
            except Exception as ex:  # shown below
                box["err"] = ex

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                self.after(80, poll)
                return
            self.busy = False
            self.find_btn.config(state="normal")
            if "err" in box:
                self.state.config(text="Couldn't: %s" % box["err"])
            else:
                done(box["ok"])
        poll()

    def connect(self):
        if self.g is None or live.game_pid() != self.g.pid:
            self.g = live.Game()
            self.la = live.LiveAttrib(self.g, self.game_root + "\\" + live_attrib_rel())
        return self.g

    def refresh(self):
        self.stop_anim()

        def work():
            self.connect()
            return live.players_on_court(self.g, self.la)

        def done(found):
            self.players = [(n, o, h) for n, o, h in found]
            self.tree.delete(*self.tree.get_children())
            for i, (n, o, h) in enumerate(self.players):
                if not n.endswith("_r"):
                    self.tree.insert("", "end", iid=str(i), text=pretty(n), values=("%.2f" % h,))
            n = len(self.tree.get_children())
            self.state.config(text="%d player(s) found (game pid %d). After a new match, press Find players again."
                              % (n, self.g.pid) if n else "No players found. Is a match on?")
        self.run("Searching the game's memory...", work, done)

    def targets(self):
        """Objects to change: selected players (and their reflections), or everyone."""
        sel = {self.players[int(i)][0] for i in self.tree.selection()}
        return [(n, o, h) for n, o, h in self.players if not sel or n in sel or n[:-2] in sel]

    def write_head(self, obj, v):
        self.g.write(obj + live.P_HEAD, struct.pack(">f", v))

    def check_alive(self):
        """The objects still belong to this match (same class pointer)."""
        try:
            return all(0x82000400 <= struct.unpack(">I", self.g.read(o, 4))[0] < 0x821b6a00
                       for _n, o, _h in self.players[:2])
        except OSError:
            return False

    def on_head(self, _=None):
        v = round(self.head.get(), 2)
        self.head_lbl.config(text="%.2f" % v)
        if not self.players or self.anim:
            return
        try:
            for n, o, _h in self.targets():
                self.write_head(o, v)
            self.show_heads(v)
        except OSError:
            self.state.config(text="The game closed or the match changed. Press Find players.")

    def show_heads(self, v):
        sel = set(self.tree.selection()) or set(self.tree.get_children())
        for iid in sel:
            self.tree.set(iid, "head", "%.2f" % v)

    def reset_heads(self):
        self.stop_anim()
        try:
            for n, o, h in self.targets():
                self.write_head(o, h)
            for iid in self.tree.get_children():
                self.tree.set(iid, "head", "%.2f" % self.players[int(iid)][2])
        except OSError:
            pass

    # ------------------------------------------------------------ animation
    def toggle_anim(self):
        if self.anim:
            self.stop_anim()
            return
        if not self.players:
            messagebox.showinfo(TITLE, "Press Find players first (during a match).", parent=self)
            return
        if not self.check_alive():
            self.state.config(text="Those players are gone (new match?). Press Find players.")
            return
        targets = self.targets()
        lo, hi, speed = float(self.vmin.get()), float(self.vmax.get()), max(0.01, float(self.speed.get()))
        mode = self.mode.current()
        # one phase per real player; a reflection follows its player
        names = sorted({n[:-2] if n.endswith("_r") else n for n, _o, _h in targets})
        phase = {n: i / max(1, len(names)) for i, n in enumerate(names)}
        wob = {n: (random.uniform(0.6, 1.6), random.uniform(0, 6.28)) for n in names}
        self.anim_stop.clear()

        def value(name, t):
            base = name[:-2] if name.endswith("_r") else name
            if mode == 0:
                x = 0.5 - 0.5 * math.cos(2 * math.pi * speed * t)
            elif mode == 1:
                x = 0.5 - 0.5 * math.cos(2 * math.pi * (speed * t - phase[base]))
            elif mode == 2:
                f, p = wob[base]
                x = 0.5 + 0.25 * math.sin(2 * math.pi * speed * f * t + p) + 0.25 * math.sin(
                    2 * math.pi * speed * 2.3 * f * t + 2 * p)
            else:
                x = (speed * t + phase[base]) % 1.0
                x = x * x  # slow swell, then snaps back
            return lo + (hi - lo) * x

        def loop():
            t0 = time.perf_counter()
            try:
                while not self.anim_stop.is_set():
                    t = time.perf_counter() - t0
                    for n, o, _h in targets:
                        self.write_head(o, value(n, t))
                    time.sleep(1 / 120)
            except OSError:
                pass
            finally:
                try:
                    for n, o, h in targets:
                        self.write_head(o, h)
                except OSError:
                    pass

        self.anim = threading.Thread(target=loop, daemon=True)
        self.anim.start()
        self.anim_btn.config(text="Stop")
        self.state.config(text="Animating %d player(s)." % len(names))

    def stop_anim(self):
        if self.anim:
            self.anim_stop.set()
            self.anim.join(1)
            self.anim = None
            self.anim_btn.config(text="Start")

    # -------------------------------------------------------------- big head
    def set_mult(self):
        try:
            self.connect()
            a = live.Game.GUEST_LO + live.BIG_HEAD_MULTIPLIER
            self.g.write(a, struct.pack(">f", float(self.mult.get())))
            got = struct.unpack(">f", self.g.read(a, 4))[0]
            self.state.config(text="Big Head multiplier is now %.2f (stock 1.6) until the game is closed." % got)
        except Exception as ex:
            messagebox.showerror(TITLE, str(ex), parent=self)

    def close(self):
        self.stop_anim()
        self.destroy()


def pretty(name):
    return " ".join(w.capitalize() for w in name.split("_"))


def live_attrib_rel():
    import paths
    return paths.ATTRIB_REL
