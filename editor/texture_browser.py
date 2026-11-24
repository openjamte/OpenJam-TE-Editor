"""Texture browser window: view, export, replace and reuse textures in a game/mod's .ast archives."""
import glob
import os
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import textures

PREVIEW = 520


class Browser(tk.Toplevel):
    def __init__(self, parent, root, archive=None, select=None):
        super().__init__(parent)
        self.title("Textures - " + root)
        self.geometry("1100x700")
        self.root_dir = root
        self.ta = None
        self.photo = None
        data = os.path.join(root, "data")
        self.archives = sorted(os.path.relpath(p, data) for p in glob.glob(os.path.join(data, "**", "*.ast"), recursive=True))
        favourites = ["xenon\\bigs\\ge_player_big.ast", "xenon\\bigs\\ge_environment_big.ast",
                      "xenon\\bigs\\fecro_big.ast", "xenon\\bigs\\ge_hud_big.ast", "xenon\\genbigs\\jersey_font_big.ast"]
        self.archives = [a for a in favourites if a in self.archives] + [a for a in self.archives if a not in favourites]

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Archive:").pack(side="left")
        self.arch = ttk.Combobox(top, state="readonly", width=60, values=self.archives)
        self.arch.pack(side="left", padx=6)
        self.arch.bind("<<ComboboxSelected>>", lambda e: self.load())
        ttk.Label(top, text="(player textures: ge_player_big; arenas: ge_environment_big; menus/headshots: fecro_big)",
                  foreground="#888").pack(side="left")

        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.flt = tk.StringVar()
        self.flt.trace_add("write", lambda *a: self.fill())
        ttk.Entry(left, textvariable=self.flt).pack(fill="x")
        self.lst = tk.Listbox(left, width=52, exportselection=False, font=("Consolas", 9))
        self.lst.pack(fill="y", expand=True)
        self.lst.bind("<<ListboxSelect>>", lambda e: self.show())

        right = ttk.Frame(body, padding=(10, 0))
        right.pack(side="left", fill="both", expand=True)
        self.name_lbl = ttk.Label(right, text="", font=("Segoe UI", 11, "bold"))
        self.name_lbl.pack(anchor="w")
        self.canvas = tk.Canvas(right, width=PREVIEW, height=PREVIEW, bg="#777", highlightthickness=0)
        self.canvas.pack(anchor="w", pady=6)
        btns = ttk.Frame(right)
        btns.pack(anchor="w")
        ttk.Button(btns, text="Export PNG...", command=self.export).pack(side="left")
        ttk.Button(btns, text="Replace with PNG/JPG...", command=self.replace).pack(side="left", padx=6)
        ttk.Button(btns, text="Copy from another texture...", command=self.reuse).pack(side="left")
        ttk.Label(right, text="Replacements are resized to the original size and format.",
                  foreground="#888").pack(anchor="w", pady=4)

        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill="x")
        self.status = ttk.Label(bottom, text="Pick an archive.")
        self.status.pack(side="left")
        ttk.Button(bottom, text="Restore original archive", command=self.restore).pack(side="right")
        ttk.Button(bottom, text="Save archive", command=self.save).pack(side="right", padx=6)
        self.protocol("WM_DELETE_WINDOW", self.close)
        if archive in self.archives:
            self.arch.set(archive)
            self.load()
            if select:
                self.flt.set(select)
                for i, (n, _idx) in enumerate(self.shown):
                    if n.lower() == select.lower():
                        self.lst.selection_set(i)
                        self.lst.see(i)
                        self.show()
                        break

    def path(self):
        return os.path.join(self.root_dir, "data", self.arch.get())

    def load(self):
        if self.ta and self.ta.pending and not messagebox.askyesno("Unsaved", "Discard unsaved texture changes?", parent=self):
            return
        self.status.config(text="Reading %s (big archives take a few seconds)..." % self.arch.get())
        self.update()
        try:
            self.ta = textures.TexArchive(self.path())
        except Exception as ex:
            messagebox.showerror("Archive", str(ex), parent=self)
            return
        self.fill()
        self.status.config(text="%d textures" % len(self.ta.textures))

    def fill(self):
        if not self.ta:
            return
        q = self.flt.get().lower()
        self.lst.delete(0, "end")
        self.shown = []
        for n, i, w, h, f in self.ta.textures:
            if q in n.lower():
                mark = "*" if i in self.ta.pending else " "
                self.lst.insert("end", "%s%-36s %4dx%-4d %s" % (mark, n[:36], w, h, f))
                self.shown.append((n, i))

    def cur(self):
        s = self.lst.curselection()
        return self.shown[s[0]] if s else (None, None)

    def show(self):
        name, idx = self.cur()
        if idx is None:
            return
        try:
            img = self.ta.image(idx)
        except Exception as ex:
            self.canvas.delete("all")
            self.name_lbl.config(text="%s  (cannot preview: %s)" % (name, ex))
            return
        w, h = img.size
        self.name_lbl.config(text="%s   %dx%d" % (name, w, h))
        s = min(PREVIEW / w, PREVIEW / h, 4)
        view = img.resize((max(1, int(w * s)), max(1, int(h * s))), Image.NEAREST if s > 1 else Image.LANCZOS)
        # checkerboard behind transparency
        bg = Image.new("RGBA", view.size, (200, 200, 200, 255))
        for y in range(0, view.size[1], 16):
            for x in range((y // 16) % 2 * 16, view.size[0], 32):
                bg.paste((160, 160, 160, 255), (x, y, x + 16, y + 16))
        bg.alpha_composite(view)
        self.photo = ImageTk.PhotoImage(bg)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)

    def export(self):
        name, idx = self.cur()
        if idx is None:
            return
        out = filedialog.asksaveasfilename(parent=self, defaultextension=".png", initialfile=name + ".png",
                                           filetypes=[("PNG", "*.png")])
        if out:
            self.ta.image(idx).save(out)
            self.status.config(text="Exported " + out)

    def _apply(self, idx, img, what):
        try:
            self.ta.replace(idx, img)
        except Exception as ex:
            messagebox.showerror("Replace", str(ex), parent=self)
            return
        sel = self.lst.curselection()
        self.fill()
        if sel:
            self.lst.selection_set(sel[0])
        self.show()
        self.status.config(text="%s (not saved; %d pending)" % (what, len(self.ta.pending)))

    def replace(self):
        name, idx = self.cur()
        if idx is None:
            return
        src = filedialog.askopenfilename(parent=self, filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.dds *.tga")])
        if src:
            self._apply(idx, Image.open(src), "Replaced %s with %s" % (name, os.path.basename(src)))

    def reuse(self):
        name, idx = self.cur()
        if idx is None:
            return
        dlg = tk.Toplevel(self)
        dlg.title("Copy into " + name)
        ttk.Label(dlg, text="Use the picture from:").pack(padx=10, pady=(10, 2), anchor="w")
        names = [n for n, *_ in self.ta.textures]
        cb = ttk.Combobox(dlg, values=names, width=50)
        cb.pack(padx=10)
        def go():
            src = next((i for n, i, *_ in self.ta.textures if n == cb.get()), None)
            if src is None:
                messagebox.showerror("Copy", "Pick a texture from the list.", parent=dlg)
                return
            dlg.destroy()
            self._apply(idx, self.ta.image(src), "Copied %s into %s" % (cb.get(), name))
        ttk.Button(dlg, text="Copy", command=go).pack(pady=10)
        cb.focus_set()

    def save(self):
        if not self.ta or not self.ta.pending:
            self.status.config(text="Nothing to save.")
            return
        self.status.config(text="Writing %s..." % self.arch.get())
        self.update()
        try:
            n = len(self.ta.pending)
            self.ta.save()
        except Exception as ex:
            messagebox.showerror("Save failed", str(ex), parent=self)
            return
        self.fill()
        self.status.config(text="Saved %d texture(s). Restart the game (or reload the mod) to see them." % n)

    def restore(self):
        if not self.ta:
            return
        b = self.path() + ".original"
        if not os.path.exists(b):
            messagebox.showinfo("Restore", "This archive has never been changed.", parent=self)
            return
        if messagebox.askyesno("Restore", "Put the original %s back?" % self.arch.get(), parent=self):
            shutil.copy2(b, self.path())
            self.ta = None
            self.load()

    def close(self):
        if self.ta and self.ta.pending and not messagebox.askyesno("Unsaved", "Close without saving textures?", parent=self):
            return
        self.destroy()
