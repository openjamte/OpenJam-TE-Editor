"""The Patches window: export your changes, make a patch from an installed mod, apply a patch."""
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import jampatch


class PatchWindow(tk.Toplevel):
    def __init__(self, app, game_root, target_root, target_label, mods):
        super().__init__(app)
        self.app, self.game_root, self.root_dir = app, game_root, target_root
        self.title("Patches - " + target_label)
        self.geometry("900x680")
        self.busy = False
        self.patch_path = None
        pad = {"padx": 10, "pady": 4}

        share = ttk.LabelFrame(self, text="Share your changes", padding=8)
        share.pack(fill="x", **pad)
        self.info = {}
        for r, (key, label, width) in enumerate((("name", "Name", 40), ("author", "Author", 30),
                                                 ("mod_version", "Version", 12), ("description", "Description", 70))):
            ttk.Label(share, text=label + ":").grid(row=r, column=0, sticky="w")
            v = tk.StringVar()
            ttk.Entry(share, textvariable=v, width=width).grid(row=r, column=1, sticky="w", padx=6, pady=1)
            self.info[key] = v
        ttk.Button(share, text="Export changes from %s..." % target_label, command=self.export).grid(
            row=0, column=2, rowspan=2, padx=12, sticky="e")
        ttk.Label(share, text="Everything you've saved in this game/mod (players, teams, rules, textures, "
                  "gameplay, tweaks), compared with the originals.", foreground="#888").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))

        frommod = ttk.LabelFrame(self, text="Make a patch from an installed mod", padding=8)
        frommod.pack(fill="x", **pad)
        self.mod_pick = ttk.Combobox(frommod, state="readonly", width=70,
                                     values=[label for label, _p in mods])
        self.mods = mods
        if mods:
            self.mod_pick.current(0)
        self.mod_pick.pack(side="left")
        ttk.Button(frommod, text="Make patch...", command=self.from_mod,
                   state="normal" if mods else "disabled").pack(side="left", padx=8)
        ttk.Label(frommod, text="Only what the mod changes from the stock game.",
                  foreground="#888").pack(side="left")

        apply_ = ttk.LabelFrame(self, text="Apply a patch to %s" % target_label, padding=8)
        apply_.pack(fill="x", **pad)
        ttk.Button(apply_, text="Choose patch...", command=self.choose).pack(side="left")
        self.apply_btn = ttk.Button(apply_, text="Apply", command=self.apply, state="disabled")
        self.apply_btn.pack(side="left", padx=8)
        ttk.Label(apply_, text="Choosing shows what it would change first. Restore originals undoes it.",
                  foreground="#888").pack(side="left")

        self.status = ttk.Label(self, text="")
        self.status.pack(fill="x", **pad)
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.text = tk.Text(box, wrap="word", height=20)
        sb = ttk.Scrollbar(box, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    # ------------------------------------------------------------- helpers
    def show(self, text):
        self.text.delete("1.0", "end")
        self.text.insert("end", text)

    def run(self, label, work, done):
        """Run work(log) in a thread; log lines appear in the box; done(result) on success."""
        if self.busy:
            return
        self.busy = True
        self.status.config(text=label + " ...")
        self.show("")
        lines, result = [], {}

        def target():
            try:
                result["value"] = work(lines.append)
            except Exception as ex:  # shown below
                result["error"] = ex

        t = threading.Thread(target=target, daemon=True)
        t.start()
        shown = 0
        while t.is_alive() or shown < len(lines):
            if shown < len(lines):
                self.text.insert("end", "\n".join(lines[shown:]) + "\n")
                self.text.see("end")
                shown = len(lines)
            self.update()
            t.join(0.05)
        self.busy = False
        if "error" in result:
            self.status.config(text=label + ": failed")
            messagebox.showerror("Patches", str(result["error"]), parent=self)
            return
        done(result["value"])

    def _info(self):
        return {k: v.get().strip() for k, v in self.info.items()}

    def _save_as(self, default):
        safe = "".join(c for c in default if c.isalnum() or c in " -_.").strip() or "changes"
        return filedialog.asksaveasfilename(parent=self, defaultextension=jampatch.EXT, initialfile=safe + jampatch.EXT,
                                            filetypes=[("NBA JAM patch", "*" + jampatch.EXT)])

    # ------------------------------------------------------------- actions
    def export(self):
        if self.app.dirty():
            messagebox.showinfo("Patches", "Save your changes in the editor first.", parent=self)
            return
        out = self._save_as(self.info["name"].get() or "My changes")
        if not out:
            return
        self.run("Exporting", lambda log: jampatch.export_edits(self.root_dir, out, self._info(), log),
                 lambda m: self._made(out, m))

    def from_mod(self):
        if not self.mods:
            return
        label, mod_root = self.mods[self.mod_pick.current()]
        info = self._info()
        info["name"] = info["name"] or label
        out = self._save_as(info["name"])
        if not out:
            return
        self.run("Comparing the mod with the base game (a minute or two)",
                 lambda log: jampatch.from_mod(mod_root, self.game_root, out, info, log),
                 lambda m: self._made(out, m))

    def _made(self, out, m):
        size = os.path.getsize(out)
        self.status.config(text="Wrote %s (%s)" % (out, _size(size)))
        self.text.insert("end", "\n" + jampatch.summary(m) + "\n\nWrote %s (%s)\n" % (out, _size(size)))
        self.text.see("end")

    def choose(self):
        p = filedialog.askopenfilename(parent=self, filetypes=[("NBA JAM patch", "*" + jampatch.EXT),
                                                               ("All files", "*.*")])
        if not p:
            return
        try:
            m = jampatch.read_manifest(p)
        except Exception as ex:
            messagebox.showerror("Patches", "Can't read that patch:\n%s" % ex, parent=self)
            return
        self.patch_path = None
        self.apply_btn.config(state="disabled")

        def done(rep):
            self.show(jampatch.summary(m) + "\n\nWhat it would do here:\n" + rep.text())
            self.patch_path = p
            self.apply_btn.config(state="normal")
            self.status.config(text="Checked %s. Press Apply to make these changes." % os.path.basename(p))

        self.run("Checking", lambda log: jampatch.apply_patch(p, self.root_dir, dry=True), done)

    def apply(self):
        if not self.patch_path:
            return
        if self.app.dirty() and not messagebox.askyesno("Patches", "Discard the unsaved changes in the editor?",
                                                        parent=self):
            return
        p = self.patch_path

        def done(rep):
            self.show(rep.text() + "\n\nDone. Restart the game (or reload the mod) to see it.")
            self.status.config(text="Applied %s" % os.path.basename(p))
            self.apply_btn.config(state="disabled")
            self.patch_path = None
            self.app.reload_after_patch()

        self.run("Applying", lambda log: jampatch.apply_patch(p, self.root_dir, log=log), done)


def _size(n):
    return "%.1f MB" % (n / 2 ** 20) if n >= 2 ** 20 else "%d KB" % max(1, n // 1024)
