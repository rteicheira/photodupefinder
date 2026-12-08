"""The window: pick folders, scan, review groups side by side, recycle the extras."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections import OrderedDict
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import imaging, scanner

try:
    from send2trash import send2trash
except Exception:  # pragma: no cover
    send2trash = None

APP_NAME = "Photo Dupe Finder"
THUMB = 340
THUMB_CACHE = 150  # thumbnails kept in memory (up to ~460 KB each at full size)
SKIPPED = "skipped"  # the loader dropped a thumbnail nobody needs any more
# Icons live in the project's top-level assets folder, next to the photodupe package.
ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
ICON_ICO = os.path.join(ASSETS, "icon.ico")
ICON_PNG = os.path.join(ASSETS, "icon.png")


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def open_with_default_app(path: str):
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def picture_label(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA, 28 -> AB, ... (like spreadsheet columns)."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def load_thumbnail(path: str, size: int) -> Image.Image | None:
    """Small upright copy of the picture, or None if it can't be read. Safe off the UI thread."""
    try:
        img = imaging.open_image(path, draft_size=(size * 2, size * 2))
        img.thumbnail((size, size))
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        return img
    except Exception:
        return None


_DRIVE_REMOVABLE, _DRIVE_REMOTE = 2, 4  # Windows GetDriveTypeW results


def drive_root(path: str) -> str:
    """The drive or network share a path is on, e.g. 'E:\\' or '\\\\nas\\photos\\'."""
    if sys.platform == "win32":
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetVolumePathNameW(path, buf, len(buf)):
            return buf.value
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    return drive + os.sep if drive else os.sep


def no_recycle_bin(paths) -> dict[str, list[str]]:
    """Paths on drives where Windows has no Recycle Bin (USB sticks, SD cards and other
    removable media, and network drives), grouped by drive. Deleting there is permanent."""
    if sys.platform != "win32":
        return {}
    import ctypes
    kinds: dict[str, int] = {}
    risky: dict[str, list[str]] = {}
    for p in paths:
        root = drive_root(p)
        if root not in kinds:
            kinds[root] = ctypes.windll.kernel32.GetDriveTypeW(root)
        if kinds[root] in (_DRIVE_REMOVABLE, _DRIVE_REMOTE):
            risky.setdefault(root, []).append(p)
    return risky


def show_in_folder(path: str):
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        open_with_default_app(os.path.dirname(path))


class App(tk.Tk):
    def __init__(self, folders: list[str] | None = None):
        super().__init__()
        self.title(APP_NAME)
        self._set_icon()
        self.geometry("1280x820")
        self.minsize(900, 600)
        self.groups: list[scanner.Group] = []
        self.current: int | None = None
        # Thumbnails: made on a background thread, kept in a small most-recently-used cache.
        self.thumbs: OrderedDict[str, ImageTk.PhotoImage] = OrderedDict()
        self.thumb_jobs: queue.Queue = queue.Queue()
        self.wanted: set[str] = set()    # thumbnail keys the shown group is still waiting for
        self.pending: set[str] = set()   # keys queued for the loader thread
        self.card_images: dict[str, tk.Label] = {}  # key -> picture label in the shown group
        self.shown_images: list = []     # keeps the shown group's images alive in Tk
        self._placeholders: dict[int, ImageTk.PhotoImage] = {}
        self.msgs: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.scanning = False
        self._build()
        threading.Thread(target=self._thumb_worker, daemon=True).start()
        for f in folders or []:
            self.folder_list.insert("end", f)
        self.after(100, self._poll)

    def _set_icon(self):
        try:
            if sys.platform == "win32":
                self.iconbitmap(default=ICON_ICO)  # crisp sizes for title bar and taskbar
            else:
                self._icon_img = tk.PhotoImage(file=ICON_PNG)
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    # ---- layout -------------------------------------------------------------
    def _build(self):
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")

        lf = ttk.LabelFrame(top, text="Folders to search", padding=6)
        lf.pack(side="left", fill="both", expand=True)
        self.folder_list = tk.Listbox(lf, height=4, selectmode="extended")
        self.folder_list.pack(side="left", fill="both", expand=True)
        fb = ttk.Frame(lf)
        fb.pack(side="left", fill="y", padx=(6, 0))
        ttk.Button(fb, text="Add folder…", command=self.add_folder).pack(fill="x")
        ttk.Button(fb, text="Remove", command=self.remove_folder).pack(fill="x", pady=4)
        self.recursive = tk.BooleanVar(value=True)
        ttk.Checkbutton(fb, text="Include subfolders", variable=self.recursive).pack(anchor="w")

        opts = ttk.LabelFrame(top, text="Match", padding=6)
        opts.pack(side="left", fill="y", padx=8)
        dv = ttk.Frame(opts)
        dv.pack(anchor="w")
        ttk.Label(dv, text="Auto-mark duplicates at least").pack(side="left")
        self.dup_pct = tk.StringVar(value=str(scanner.DUPLICATE_SIMILARITY))
        ttk.Spinbox(dv, from_=1, to=100, increment=1, width=4, textvariable=self.dup_pct
                    ).pack(side="left", padx=2)
        ttk.Label(dv, text="% alike").pack(side="left")
        rv = ttk.Frame(opts)
        rv.pack(anchor="w", pady=(4, 0))
        self.review = tk.BooleanVar(value=True)
        ttk.Checkbutton(rv, variable=self.review, text="Flag pictures at least"
                        ).pack(side="left")
        self.review_pct = tk.StringVar(value=str(scanner.REVIEW_SIMILARITY))
        ttk.Spinbox(rv, from_=1, to=100, increment=1, width=4, textvariable=self.review_pct
                    ).pack(side="left", padx=2)
        ttk.Label(rv, text="% alike for review").pack(side="left")
        exts = sorted(e[1:].upper() for e in imaging.supported_extensions())
        ttk.Label(opts, text="Reads: " + ", ".join(exts), wraplength=260,
                  foreground="#666").pack(anchor="w", pady=(6, 0))

        act = ttk.Frame(top)
        act.pack(side="left", fill="y")
        self.scan_btn = ttk.Button(act, text="Find duplicates", command=self.start_scan)
        self.scan_btn.pack(fill="x", ipady=6)
        self.cancel_btn = ttk.Button(act, text="Cancel", command=self.cancel.set, state="disabled")
        self.cancel_btn.pack(fill="x", pady=4)

        prog = ttk.Frame(self, padding=(8, 0))
        prog.pack(fill="x")
        self.progress = ttk.Progressbar(prog, mode="determinate")
        self.progress.pack(fill="x")
        self.status = tk.StringVar(value="Add one or more folders, then click Find duplicates.")
        ttk.Label(prog, textvariable=self.status).pack(anchor="w", pady=2)

        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=4)

        left = ttk.Frame(body)
        self.tree = ttk.Treeview(left, columns=("n", "kind", "save"), show="headings",
                                 selectmode="browse")
        for col, text, w in (("n", "Files", 50), ("kind", "Match", 150), ("save", "Frees", 80)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=w, anchor="w")
        sb = ttk.Scrollbar(left, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        body.add(left, weight=1)

        right = ttk.Frame(body)
        self.canvas = tk.Canvas(right, highlightthickness=0, background="#f4f4f4")
        hs = ttk.Scrollbar(right, orient="horizontal", command=self.canvas.xview)
        vs = ttk.Scrollbar(right, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hs.set, yscrollcommand=vs.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        self.cards = ttk.Frame(self.canvas, padding=6)
        self.canvas.create_window((0, 0), window=self.cards, anchor="nw")
        self.cards.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        body.add(right, weight=4)

        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill="x")
        self.summary = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.summary).pack(side="left")
        self.del_btn = ttk.Button(bottom, text="Move marked to Recycle Bin",
                                  command=self.delete_marked, state="disabled")
        self.del_btn.pack(side="right", ipady=4)
        ttk.Button(bottom, text="Unmark all", command=self.unmark_all).pack(side="right", padx=4)
        ttk.Button(bottom, text="Auto-mark all", command=self.automark_all).pack(side="right")

        self.bind("<Down>", lambda e: self._step(1))
        self.bind("<Up>", lambda e: self._step(-1))

    # ---- folders ------------------------------------------------------------
    def add_folder(self):
        d = filedialog.askdirectory(title="Choose a folder of photos")
        if d and os.path.normpath(d) not in self.folder_list.get(0, "end"):
            self.folder_list.insert("end", os.path.normpath(d))

    def remove_folder(self):
        for i in reversed(self.folder_list.curselection()):
            self.folder_list.delete(i)

    # ---- scanning -----------------------------------------------------------
    def start_scan(self):
        folders = list(self.folder_list.get(0, "end"))
        if not folders:
            messagebox.showinfo(APP_NAME, "Add at least one folder first.")
            return
        dup = self._read_pct(self.dup_pct, "duplicate")
        if dup is None:
            return
        review = None
        if self.review.get():
            review = self._read_pct(self.review_pct, "review")
            if review is None:
                return
        self.cancel.clear()
        self.scanning = True
        self.scan_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.del_btn.configure(state="disabled")
        threshold = scanner.radius_for(dup)
        recursive = self.recursive.get()
        threading.Thread(target=self._scan_worker, args=(folders, recursive, threshold, review),
                         daemon=True).start()

    def _read_pct(self, var, what):
        try:
            v = int(float(var.get()))
        except ValueError:
            v = 0
        if not 1 <= v <= 100:
            messagebox.showinfo(APP_NAME, f"Enter a {what} percentage from 1 to 100.")
            return None
        return v

    def _scan_worker(self, folders, recursive, threshold, review):
        try:
            t0 = time.time()
            self.msgs.put(("status", "Looking for image files…"))
            folder_errors: list[str] = []
            paths = scanner.find_files(folders, recursive, folder_errors, self.cancel)
            if self.cancel.is_set():
                self.msgs.put(("done", None, [], "Scan cancelled."))
                return
            self.msgs.put(("status", f"Found {len(paths):,} images. Reading them…"))

            def prog(done, total):
                self.msgs.put(("progress", done, total))

            fps, errors = scanner.fingerprint_all(paths, prog, self.cancel)
            errors = [f"Folder skipped: {e}" for e in folder_errors] + errors
            if self.cancel.is_set():
                self.msgs.put(("done", None, errors, "Scan cancelled."))
                return
            groups = scanner.group_duplicates(fps, threshold, review)
            secs = time.time() - t0
            note = (f"Checked {len(fps):,} images in {secs:.0f}s. "
                    f"Found {sum(not g.review for g in groups):,} groups of duplicates"
                    f" and {sum(g.review for g in groups):,} to review.")
            if errors:
                note += f" {len(errors)} files or folders could not be read (see Errors window)."
            self.msgs.put(("done", groups, errors, note))
        except Exception as e:  # show, don't crash
            self.msgs.put(("done", None, [str(e)], f"Scan failed: {e}"))

    def _poll(self):
        try:
            while True:
                m = self.msgs.get_nowait()
                if m[0] == "status":
                    self.status.set(m[1])
                elif m[0] == "progress":
                    _, done, total = m
                    self.progress.configure(maximum=max(total, 1), value=done)
                    self.status.set(f"Reading images: {done:,} of {total:,}")
                elif m[0] == "thumb":
                    self._thumb_ready(*m[1:])
                elif m[0] == "done":
                    _, groups, errors, note = m  # groups is None when cancelled or failed
                    self.scanning = False
                    self.scan_btn.configure(state="normal")
                    self.cancel_btn.configure(state="disabled")
                    if groups is None:  # keep the previous results
                        if self.groups:
                            note += " The previous results are still shown."
                        self._update_summary()
                    else:
                        self.groups = groups
                        self._fill_tree()
                    self.status.set(note)
                    if errors:
                        self._show_errors(errors)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _show_errors(self, errors):
        w = tk.Toplevel(self)
        w.title("Files and folders that could not be read")
        t = tk.Text(w, width=110, height=20, wrap="none")
        t.insert("1.0", "\n".join(errors))
        t.pack(fill="both", expand=True)

    # ---- review -------------------------------------------------------------
    def _fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.thumbs.clear()
        for i, g in enumerate(self.groups):
            self.tree.insert("", "end", iid=str(i), values=self._row(g),
                             tags=("review",) if g.review else ())
        self.tree.tag_configure("review", background="#fff4c2")
        self._update_summary()
        if self.groups:
            self.tree.selection_set("0")
            self.tree.see("0")
        else:
            self._show_group(None)

    def _row(self, g):
        if g.review:
            kind = f"Review · {g.similarity}% alike"
        else:
            kind = "Identical files" if g.identical else f"{g.similarity}% alike"
        freed = sum(f["size"] for f in g.files if f["path"] in g.marked)
        return (len(g.files), kind, human_size(freed) if freed else "")

    def _on_select(self):
        sel = self.tree.selection()
        self._show_group(int(sel[0]) if sel else None)

    def _step(self, d):
        # The tree, folder list and number boxes use the arrow keys themselves.
        if not self.groups or isinstance(self.focus_get(),
                                         (ttk.Treeview, tk.Listbox, tk.Entry, ttk.Entry)):
            return
        i = (self.current or 0) + d
        if 0 <= i < len(self.groups):
            self.tree.selection_set(str(i))
            self.tree.see(str(i))

    # ---- thumbnails ---------------------------------------------------------
    def _thumb_worker(self):
        """Background thread: makes thumbnails so slow files (RAW, huge PNGs) don't
        freeze the window. Tk images must be made on the UI thread, so it hands back
        plain PIL images through self.msgs."""
        while True:
            key, path, size = self.thumb_jobs.get()
            if key not in self.wanted:  # the user has moved on to another group
                self.msgs.put(("thumb", key, path, size, SKIPPED))
                continue
            self.msgs.put(("thumb", key, path, size, load_thumbnail(path, size)))

    def _thumb_ready(self, key, path, size, img):
        self.pending.discard(key)
        if img is SKIPPED:
            if key in self.wanted:  # skipped, but the user came back to this group since
                self.pending.add(key)
                self.thumb_jobs.put((key, path, size))
            return
        ph = ImageTk.PhotoImage(img) if img is not None else self._placeholder(size)
        self._cache_thumb(key, ph)
        if key in self.wanted:
            self.wanted.discard(key)
            lbl = self.card_images.get(key)
            if lbl is not None and lbl.winfo_exists():
                lbl.configure(image=ph)
                self.shown_images.append(ph)

    def _placeholder(self, size):
        """Grey box shown while a thumbnail loads, or when a file can't be read."""
        if size not in self._placeholders:
            self._placeholders[size] = ImageTk.PhotoImage(
                Image.new("RGB", (size, size // 2), "#ddd"))
        return self._placeholders[size]

    def _cached_thumb(self, key):
        ph = self.thumbs.get(key)
        if ph is not None:
            self.thumbs.move_to_end(key)
        return ph

    def _cache_thumb(self, key, ph):
        self.thumbs[key] = ph
        self.thumbs.move_to_end(key)
        while len(self.thumbs) > THUMB_CACHE:
            self.thumbs.popitem(last=False)  # shown_images keeps on-screen ones alive

    def _show_group(self, idx):
        self.current = idx
        for w in self.cards.winfo_children():
            w.destroy()
        self.card_images = {}
        self.shown_images = []
        self.wanted = set()
        if idx is None:
            return
        g = self.groups[idx]
        self.update_idletasks()
        # fit all copies side by side when there is room, but never smaller than 200px
        avail = max(self.canvas.winfo_width(), 600)
        size = max(220, min(THUMB, avail // len(g.files) - 40))
        best_px = max(f["width"] * f["height"] for f in g.files)
        set_of = {id(f): n for n, c in enumerate(g.clusters, 1) for f in c}
        webp_rule = {id(c[0]) for c in g.clusters
                     if {"GIF", "WEBP"} <= {f["format"] for f in c}}
        need: list[tuple[str, str]] = []  # thumbnails still to make: (key, path)
        for col, f in enumerate(g.files):
            marked = f["path"] in g.marked
            card = tk.Frame(self.cards, bd=3, relief="solid", padx=6, pady=6,
                            highlightthickness=0,
                            background="#ffe3e3" if marked else "#e6f4e6")
            card.grid(row=0, column=col, padx=6, sticky="n")
            key = f"{size}|{f['path']}"
            ph = self._cached_thumb(key)
            if ph is None:
                need.append((key, f["path"]))
                ph = self._placeholder(size)
            self.shown_images.append(ph)
            lbl = tk.Label(card, image=ph, width=size, height=size,
                           background=card["background"], cursor="hand2")
            lbl.pack()
            self.card_images[key] = lbl
            lbl.bind("<Double-Button-1>", lambda e, p=f["path"]: open_with_default_app(p))
            lbl.bind("<Button-1>", lambda e, p=f["path"]: self._toggle(p))
            state = tk.Label(card, text="DELETE" if marked else "KEEP",
                             font=("Segoe UI", 12, "bold"),
                             foreground="#b00000" if marked else "#1a6e1a",
                             background=card["background"])
            state.pack(pady=(4, 2))
            if g.review:
                tk.Label(card, text=f"Picture {picture_label(set_of[id(f)])}",
                         font=("Segoe UI", 10, "bold"), foreground="#8a6500",
                         background=card["background"]).pack()
            if id(f) in webp_rule:
                tk.Label(card, text="WEBP kept over GIF", foreground="#555",
                         background=card["background"]).pack()
            px = f["width"] * f["height"]
            info = [
                (f"{f['width']} × {f['height']}" + ("  (largest)" if px == best_px else ""),
                 px == best_px),
                (f"{f['format']}  ·  {human_size(f['size'])}", False),
                (time.strftime("Modified %Y-%m-%d %H:%M", time.localtime(f["mtime"])), False),
            ]
            for text, bold in info:
                tk.Label(card, text=text, background=card["background"],
                         font=("Segoe UI", 10, "bold" if bold else "normal")).pack(anchor="w")
            tk.Label(card, text=os.path.dirname(f["path"]) + os.sep, wraplength=size,
                     justify="left", foreground="#555", background=card["background"]
                     ).pack(anchor="w")
            tk.Label(card, text=os.path.basename(f["path"]), wraplength=size, justify="left",
                     font=("Segoe UI", 10, "bold"), background=card["background"]
                     ).pack(anchor="w")
            row = tk.Frame(card, background=card["background"])
            row.pack(fill="x", pady=(6, 0))
            ttk.Button(row, text="Keep" if marked else "Delete",
                       command=lambda p=f["path"]: self._toggle(p)).pack(side="left")
            ttk.Button(row, text="Open", command=lambda p=f["path"]: open_with_default_app(p)
                       ).pack(side="left", padx=4)
            ttk.Button(row, text="Folder", command=lambda p=f["path"]: show_in_folder(p)
                       ).pack(side="left")
        hint = "Click a picture to switch Keep / Delete. Double-click to open it."
        if g.review:
            hint = (f"REVIEW: these are only about {g.similarity}% alike, so every different "
                    "picture (A, B, ...) is kept. Only extra copies of the same picture are "
                    "marked. " + hint)
        tk.Label(self.cards, text=hint, wraplength=max(avail - 40, 400), justify="left", foreground="#666", background="#f4f4f4"
                 ).grid(row=1, column=0, columnspan=max(len(g.files), 1), sticky="w", pady=6)
        self.canvas.xview_moveto(0)
        self.wanted = {k for k, _ in need}
        for key, path in need:
            if key not in self.pending:  # already queued after a quick re-render
                self.pending.add(key)
                self.thumb_jobs.put((key, path, size))

    def _toggle(self, path):
        g = self.groups[self.current]
        g.marked ^= {path}
        self.tree.item(str(self.current), values=self._row(g))
        self._update_summary()
        self._show_group(self.current)

    def _update_summary(self):
        n = sum(len(g.marked) for g in self.groups)
        size = sum(f["size"] for g in self.groups for f in g.files if f["path"] in g.marked)
        self.summary.set(f"{n:,} files marked for deletion ({human_size(size)})" if n else
                         ("Nothing marked." if self.groups else ""))
        self.del_btn.configure(state="normal" if n and not self.scanning else "disabled")

    def automark_all(self):
        for i, g in enumerate(self.groups):
            g.marked = g.default_marks()
            self.tree.item(str(i), values=self._row(g))
        self._update_summary()
        if self.current is not None:
            self._show_group(self.current)

    def unmark_all(self):
        for i, g in enumerate(self.groups):
            g.marked = set()
            self.tree.item(str(i), values=self._row(g))
        self._update_summary()
        if self.current is not None:
            self._show_group(self.current)

    def delete_marked(self):
        if send2trash is None:
            messagebox.showerror(APP_NAME, "The send2trash package is missing, so nothing "
                                 "was deleted. Run setup again.")
            return
        all_gone = [i + 1 for i, g in enumerate(self.groups)
                    if g.files and {f["path"] for f in g.files} <= g.marked]
        if all_gone:
            messagebox.showwarning(
                APP_NAME, "Every copy is marked in group(s) "
                + ", ".join(map(str, all_gone[:10]))
                + ". Keep at least one copy in each group first.")
            return
        paths = [p for g in self.groups for p in g.marked]
        size = sum(f["size"] for g in self.groups for f in g.files if f["path"] in g.marked)
        risky = no_recycle_bin(paths)
        if risky:
            n_risky = sum(len(v) for v in risky.values())
            drives = ", ".join(sorted(risky))
            question = (
                f"WARNING: {n_risky:,} of the {len(paths):,} marked files are on removable "
                f"media or a network drive ({drives}).\n\n"
                "Windows has no Recycle Bin there, so those files will be PERMANENTLY "
                "deleted and can't be restored.\n\n"
                f"Delete {len(paths):,} files ({human_size(size)}) anyway?")
            if not messagebox.askyesno(APP_NAME, question, icon="warning", default="no"):
                return
        elif not messagebox.askyesno(
                APP_NAME, f"Move {len(paths):,} files ({human_size(size)}) to the Recycle Bin?"):
            return
        failed = []
        for p in paths:
            try:
                send2trash(p)
            except Exception as e:
                failed.append(f"{p}: {e}")
        failed_paths = {e.split(": ", 1)[0] for e in failed}
        removed = set(paths) - failed_paths
        for g in self.groups:
            g.drop(removed)
        self.groups = [g for g in self.groups if len(g.files) > 1]
        self._fill_tree()
        self.status.set(f"Moved {len(removed):,} files to the Recycle Bin."
                        + (f" {len(failed)} failed." if failed else ""))
        if failed:
            self._show_errors(failed)


def main(argv: list[str] | None = None):
    argv = sys.argv[1:] if argv is None else argv
    if sys.platform == "win32":
        try:  # sharp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:  # show our icon on the taskbar instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PhotoDupeFinder")
        except Exception:
            pass
    App([a for a in argv if os.path.isdir(a)]).mainloop()
