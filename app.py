import ctypes
import hashlib
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

ATTRIBUTION_URL = "https://www.flaticon.com/free-icons/copy"

if sys.platform == "win32":
    try:
        ctypes.windll.ntdll.RtlSetProcessPlaceholderCompatibilityMode(1)
    except Exception:
        pass

APP_VERSION = "1.0.0"
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
PARTIAL_HASH_BYTES = 65536
UI_UPDATE_INTERVAL = 0.1

BG_APP = "#18181b"
BG_SURFACE = "#27272a"
BG_CARD = "#1f1f23"
BG_ELEVATED = "#3f3f46"
BG_HOVER = "#2e3440"
FG_PRIMARY = "#f4f4f5"
FG_MUTED = "#a1a1aa"
ACCENT = "#2563eb"
ACCENT_HOVER = "#3b82f6"
DANGER = "#dc2626"
DANGER_HOVER = "#ef4444"
WARN = "#d97706"
WARN_HOVER = "#f59e0b"


def resource_path(relative_path: str) -> str:
    """Resolve asset path for both source execution and PyInstaller bundles."""
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


def enable_dpi_awareness():
    """Enable Windows DPI awareness and custom taskbar AppUserModelID before Tk root."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("twinclean.app.1")
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def apply_dark_titlebar(root):
    """Apply Windows 10/11 immersive dark mode to the native title bar."""
    if sys.platform != "win32":
        return
    root.update_idletasks()
    try:
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
            if res == 0:
                break
    except Exception:
        pass


def is_cloud_placeholder(path: str) -> bool:
    """Return True if path is an unhydrated Windows cloud-only placeholder."""
    if sys.platform != "win32":
        return False
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(path)
        if attrs == 0xFFFFFFFF:
            return False
        return bool(attrs & (FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS))
    except Exception:
        return False


class DuplicateFinderApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"TwinClean v{APP_VERSION} — Detektor File Duplikat")
        self.root.geometry("1220x760")
        self.root.minsize(960, 600)
        self.root.configure(bg=BG_APP)
        apply_dark_titlebar(self.root)
        self._icon_raw = None
        self._header_logo = None
        self._apply_icons()

        self.selected_dir = tk.StringVar()
        self.selection_summary = tk.StringVar(value="0 file dipilih")
        self.duplicates = []
        self.selected_files = set()
        self._row_base_tags = {}
        self.abort_flag = False
        self.is_scanning = False
        self.ui_queue = queue.Queue()
        self._last_ui_update = 0.0

        self._configure_styles()
        self.setup_ui()
        self.root.after(50, self._poll_queue)

    def _apply_icons(self):
        """Load window, taskbar, and header logos from bundled resources."""
        ico_path = resource_path("copy.ico")
        if os.path.isfile(ico_path):
            try:
                self.root.iconbitmap(ico_path)
            except Exception:
                pass

        png_path = resource_path("copy.png")
        if os.path.isfile(png_path):
            try:
                self._icon_raw = tk.PhotoImage(file=png_path)
                self.root.iconphoto(True, self._icon_raw)
                width = self._icon_raw.width()
                target = 36
                if width > target:
                    step = max(1, round(width / target))
                    self._header_logo = self._icon_raw.subsample(step, step)
                else:
                    self._header_logo = self._icon_raw
            except Exception:
                pass

    def _configure_styles(self):
        """Configure modern dark ttk styles using the clam theme."""
        style = ttk.Style()
        style.theme_use("clam")

        style.configure(
            ".",
            background=BG_APP,
            foreground=FG_PRIMARY,
            fieldbackground=BG_CARD,
            troughcolor=BG_SURFACE,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure("App.TFrame", background=BG_APP)
        style.configure("Card.TFrame", background=BG_SURFACE)

        style.configure("Title.TLabel", background=BG_APP, foreground=FG_PRIMARY, font=("Segoe UI", 16, "bold"))
        style.configure("Subtitle.TLabel", background=BG_APP, foreground=FG_MUTED, font=("Segoe UI", 9))
        style.configure("Badge.TLabel", background=BG_SURFACE, foreground=FG_PRIMARY, font=("Segoe UI", 9, "bold"), padding=(10, 5))
        style.configure("Card.TLabel", background=BG_SURFACE, foreground=FG_MUTED, font=("Segoe UI", 9, "bold"))
        style.configure("Status.TLabel", background=BG_APP, foreground=FG_MUTED, font=("Segoe UI", 9))
        style.configure("Footer.TLabel", background=BG_APP, foreground="#71717a", font=("Segoe UI", 8))
        style.configure("Heart.TLabel", background=BG_APP, foreground="#ef4444", font=("Segoe UI", 8))
        style.configure("Link.TLabel", background=BG_APP, foreground="#60a5fa", font=("Segoe UI", 8, "underline"))

        style.configure(
            "Modern.TEntry",
            fieldbackground=BG_APP,
            foreground=FG_PRIMARY,
            insertcolor=FG_PRIMARY,
            bordercolor=BG_ELEVATED,
            lightcolor=ACCENT,
            darkcolor=BG_ELEVATED,
            borderwidth=1,
            padding=(10, 7),
        )

        style.configure(
            "Secondary.TButton",
            background=BG_ELEVATED,
            foreground=FG_PRIMARY,
            font=("Segoe UI", 9, "bold"),
            padding=(14, 7),
            borderwidth=0,
            focuscolor=BG_ELEVATED,
        )
        style.map(
            "Secondary.TButton",
            background=[("disabled", BG_SURFACE), ("active", "#52525b"), ("pressed", "#52525b")],
            foreground=[("disabled", "#71717a")],
        )

        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            padding=(16, 7),
            borderwidth=0,
            focuscolor=ACCENT,
        )
        style.map(
            "Accent.TButton",
            background=[("disabled", BG_SURFACE), ("active", ACCENT_HOVER), ("pressed", ACCENT_HOVER)],
            foreground=[("disabled", "#71717a")],
        )

        style.configure(
            "Warn.TButton",
            background=WARN,
            foreground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            padding=(14, 7),
            borderwidth=0,
            focuscolor=WARN,
        )
        style.map(
            "Warn.TButton",
            background=[("disabled", BG_SURFACE), ("active", WARN_HOVER), ("pressed", WARN_HOVER)],
            foreground=[("disabled", "#71717a")],
        )

        style.configure(
            "Danger.TButton",
            background=DANGER,
            foreground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            padding=(16, 7),
            borderwidth=0,
            focuscolor=DANGER,
        )
        style.map(
            "Danger.TButton",
            background=[("disabled", BG_SURFACE), ("active", DANGER_HOVER), ("pressed", DANGER_HOVER)],
            foreground=[("disabled", "#71717a")],
        )

        style.configure(
            "Modern.Treeview",
            background=BG_CARD,
            fieldbackground=BG_CARD,
            foreground=FG_PRIMARY,
            rowheight=30,
            borderwidth=0,
            relief="flat",
            font=("Segoe UI", 9),
        )
        style.map(
            "Modern.Treeview",
            background=[("selected", "#1d4ed8")],
            foreground=[("selected", "#ffffff")],
        )
        style.configure(
            "Modern.Treeview.Heading",
            background=BG_SURFACE,
            foreground=FG_MUTED,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            borderwidth=0,
            padding=(8, 8),
        )
        style.map("Modern.Treeview.Heading", background=[("active", BG_ELEVATED)])
        style.layout("Modern.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        style.configure(
            "Modern.Horizontal.TProgressbar",
            troughcolor=BG_SURFACE,
            background=ACCENT,
            borderwidth=0,
            thickness=8,
        )
        style.configure(
            "Vertical.TScrollbar",
            background=BG_ELEVATED,
            troughcolor=BG_CARD,
            arrowcolor=FG_MUTED,
            borderwidth=0,
            gripcount=0,
        )
        style.configure(
            "Horizontal.TScrollbar",
            background=BG_ELEVATED,
            troughcolor=BG_CARD,
            arrowcolor=FG_MUTED,
            borderwidth=0,
            gripcount=0,
        )

    def setup_ui(self):
        container = ttk.Frame(self.root, style="App.TFrame", padding=(18, 14, 18, 12))
        container.pack(fill=tk.BOTH, expand=True)

        # Header
        header = ttk.Frame(container, style="App.TFrame")
        header.pack(fill=tk.X, pady=(0, 12))

        if self._header_logo is not None:
            ttk.Label(header, image=self._header_logo, style="Subtitle.TLabel").pack(
                side=tk.LEFT, padx=(0, 12)
            )

        title_box = ttk.Frame(header, style="App.TFrame")
        title_box.pack(side=tk.LEFT)
        ttk.Label(title_box, text=f"TwinClean v{APP_VERSION}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title_box, text="Detektor & Pembersih File Duplikat", style="Subtitle.TLabel").pack(anchor="w")

        ttk.Label(header, textvariable=self.selection_summary, style="Badge.TLabel").pack(side=tk.RIGHT, anchor="center")

        # Toolbar card
        toolbar = ttk.Frame(container, style="Card.TFrame", padding=(14, 12))
        toolbar.pack(fill=tk.X, pady=(0, 12))

        ttk.Label(toolbar, text="FOLDER TARGET", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 10))
        ttk.Entry(toolbar, textvariable=self.selected_dir, style="Modern.TEntry").pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10)
        )
        ttk.Button(toolbar, text="Browse", style="Secondary.TButton", command=self.browse_directory).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        self.scan_btn = ttk.Button(
            toolbar, text="Cari Duplikat", style="Accent.TButton", command=self.find_duplicates
        )
        self.scan_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.stop_btn = ttk.Button(
            toolbar, text="Stop", style="Warn.TButton", command=self.stop_process, state=tk.DISABLED
        )
        self.stop_btn.pack(side=tk.LEFT)

        # Table card
        table_card = ttk.Frame(container, style="Card.TFrame", padding=1)
        table_card.pack(fill=tk.BOTH, expand=True, pady=(0, 12))

        columns = ("selected", "group", "name", "date", "type", "size", "path")
        self.tree_scroll_y = ttk.Scrollbar(table_card, orient=tk.VERTICAL, style="Vertical.TScrollbar")
        self.tree_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_scroll_x = ttk.Scrollbar(table_card, orient=tk.HORIZONTAL, style="Horizontal.TScrollbar")
        self.tree_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)

        self.tree = ttk.Treeview(
            table_card,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="Modern.Treeview",
            yscrollcommand=self.tree_scroll_y.set,
            xscrollcommand=self.tree_scroll_x.set,
        )
        self.tree_scroll_y.config(command=self.tree.yview)
        self.tree_scroll_x.config(command=self.tree.xview)

        col_specs = {
            "selected": ("✓", 48, tk.CENTER, False),
            "group": ("Grup", 64, tk.CENTER, False),
            "name": ("Nama File", 230, tk.W, False),
            "date": ("Tanggal", 145, tk.CENTER, False),
            "type": ("Tipe", 75, tk.CENTER, False),
            "size": ("Ukuran", 95, tk.E, False),
            "path": ("Lokasi Path", 480, tk.W, True),
        }
        for col, (heading, width, anchor, stretch) in col_specs.items():
            self.tree.heading(col, text=heading, anchor=anchor)
            self.tree.column(col, width=width, minwidth=44, anchor=anchor, stretch=stretch)

        self.tree.tag_configure("grp_even", background=BG_CARD)
        self.tree.tag_configure("grp_odd", background="#232329")
        self.tree.tag_configure("hover", background=BG_HOVER)
        self.tree.pack(fill=tk.BOTH, expand=True)

        self.tree_hover_row = None
        self.root.bind_all("<Motion>", self.on_hover, add="+")
        self.tree.bind("<Button-1>", self.toggle_selection)
        self.tree.bind("<Double-1>", self.open_in_explorer)

        # Bottom status & actions
        bottom_bar = ttk.Frame(container, style="App.TFrame")
        bottom_bar.pack(fill=tk.X)

        status_box = ttk.Frame(bottom_bar, style="App.TFrame")
        status_box.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 16))

        self.progress = ttk.Progressbar(
            status_box,
            orient="horizontal",
            mode="determinate",
            maximum=100,
            length=260,
            style="Modern.Horizontal.TProgressbar",
        )
        self.progress.pack(side=tk.LEFT, padx=(0, 12))

        self.progress_label = ttk.Label(status_box, text="Pilih folder untuk mulai memindai.", style="Status.TLabel")
        self.progress_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        actions_box = ttk.Frame(bottom_bar, style="App.TFrame")
        actions_box.pack(side=tk.RIGHT)

        self.restart_btn = ttk.Button(
            actions_box, text="Restart", style="Secondary.TButton", command=self.restart_app
        )
        self.restart_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.delete_btn = ttk.Button(
            actions_box, text="Hapus File Terpilih", style="Danger.TButton", command=self.confirm_delete
        )
        self.delete_btn.pack(side=tk.LEFT)

        footer_box = ttk.Frame(container, style="App.TFrame")
        footer_box.pack(anchor="center", pady=(10, 0))

        ttk.Label(
            footer_box,
            text="2025 © Made with ",
            style="Footer.TLabel",
        ).pack(side=tk.LEFT)
        ttk.Label(
            footer_box,
            text="\u2764",
            style="Heart.TLabel",
        ).pack(side=tk.LEFT)
        ttk.Label(
            footer_box,
            text=" Gilang Wahyu Prasetyo",
            style="Footer.TLabel",
        ).pack(side=tk.LEFT)

        ttk.Label(footer_box, text="  •  ", style="Footer.TLabel").pack(side=tk.LEFT)

        attr_link = ttk.Label(
            footer_box,
            text="Copy icons created by Rizki Ahmad Fauzi - Flaticon",
            style="Link.TLabel",
            cursor="hand2",
        )
        attr_link.pack(side=tk.LEFT)
        attr_link.bind("<Button-1>", lambda _e: webbrowser.open_new_tab(ATTRIBUTION_URL))

    def _update_selection_badge(self):
        self.selection_summary.set(f"{len(self.selected_files)} file dipilih")

    def on_hover(self, event):
        if event.widget is not self.tree:
            if self.tree_hover_row and self.tree_hover_row in self._row_base_tags:
                try:
                    self.tree.item(self.tree_hover_row, tags=(self._row_base_tags[self.tree_hover_row],))
                except tk.TclError:
                    pass
                self.tree_hover_row = None
            return

        region = self.tree.identify("region", event.x, event.y)
        row_id = self.tree.identify_row(event.y)

        if self.tree_hover_row and self.tree_hover_row not in self._row_base_tags:
            self.tree_hover_row = None

        if region == "cell" and row_id:
            if self.tree_hover_row != row_id:
                if self.tree_hover_row and self.tree_hover_row in self._row_base_tags:
                    self.tree.item(self.tree_hover_row, tags=(self._row_base_tags[self.tree_hover_row],))
                self.tree_hover_row = row_id
                if row_id in self._row_base_tags:
                    self.tree.item(row_id, tags=("hover",))
        elif self.tree_hover_row:
            if self.tree_hover_row in self._row_base_tags:
                self.tree.item(self.tree_hover_row, tags=(self._row_base_tags[self.tree_hover_row],))
            self.tree_hover_row = None

    def browse_directory(self):
        dir_path = filedialog.askdirectory()
        if dir_path:
            self.selected_dir.set(os.path.normpath(dir_path))

    def _emit_progress(self, mode, value, label, force=False):
        """Throttle progress events pushed from worker thread to UI queue."""
        now = time.monotonic()
        if not force and (now - self._last_ui_update) < UI_UPDATE_INTERVAL:
            return
        self._last_ui_update = now
        self.ui_queue.put(("progress", mode, value, label))

    def _set_scanning_ui(self, scanning: bool):
        self.is_scanning = scanning
        self.scan_btn.config(state=tk.DISABLED if scanning else tk.NORMAL)
        self.stop_btn.config(state=tk.NORMAL if scanning else tk.DISABLED)
        self.delete_btn.config(state=tk.DISABLED if scanning else tk.NORMAL)

    def _poll_queue(self):
        """Process worker-thread UI updates safely on Tkinter main thread."""
        try:
            while True:
                msg = self.ui_queue.get_nowait()
                kind = msg[0]
                if kind == "progress":
                    _, mode, value, label = msg
                    if str(self.progress["mode"]) != mode:
                        self.progress.stop()
                        self.progress.config(mode=mode)
                        if mode == "indeterminate":
                            self.progress.start(15)
                    if mode == "determinate":
                        self.progress["value"] = value
                    self.progress_label.config(text=label)
                elif kind == "done":
                    _, rows, status_text, info_msg = msg
                    self.progress.stop()
                    self.progress.config(mode="determinate")
                    self.progress["value"] = 100 if rows else 0
                    self.progress_label.config(text=status_text)
                    for group_tag, row in rows:
                        item_id = self.tree.insert("", "end", values=row, tags=(group_tag,))
                        self._row_base_tags[item_id] = group_tag
                    self._set_scanning_ui(False)
                    if info_msg:
                        messagebox.showinfo("Hasil", info_msg)
                elif kind == "aborted":
                    self.progress.stop()
                    self.progress.config(mode="determinate")
                    self.progress["value"] = 0
                    self.progress_label.config(text="Dibatalkan!")
                    self._set_scanning_ui(False)
        except queue.Empty:
            pass
        finally:
            self.root.after(50, self._poll_queue)

    def hash_file(self, path, max_bytes=None):
        """Compute MD5 hash of a local file, optionally capped at max_bytes."""
        if is_cloud_placeholder(path):
            return None
        hasher = hashlib.md5()
        remaining = max_bytes
        try:
            with open(path, "rb") as f:
                while True:
                    if self.abort_flag:
                        return None
                    read_size = 65536 if remaining is None else min(65536, remaining)
                    if read_size <= 0:
                        break
                    chunk = f.read(read_size)
                    if not chunk:
                        break
                    hasher.update(chunk)
                    if remaining is not None:
                        remaining -= len(chunk)
            return hasher.hexdigest()
        except Exception:
            return None

    def find_duplicates(self):
        if self.is_scanning:
            return

        raw_dir = self.selected_dir.get().strip()
        directory = os.path.normpath(raw_dir) if raw_dir else ""
        if not directory or not os.path.isdir(directory):
            messagebox.showerror("Error", "Direktori tidak valid.")
            return

        self.abort_flag = False
        self._set_scanning_ui(True)
        self.tree_hover_row = None
        self._row_base_tags.clear()
        self.tree.delete(*self.tree.get_children())
        self.duplicates.clear()
        self.selected_files.clear()
        self._update_selection_badge()

        worker = threading.Thread(target=self._scan_worker, args=(directory,), daemon=True)
        worker.start()

    def _scan_worker(self, directory: str):
        """Run 3-pass duplicate scan (size, partial hash, full hash) in background."""
        try:
            size_groups = {}
            total_scanned = 0
            self._emit_progress("indeterminate", 0, "Memindai ukuran berkas...", force=True)

            for foldername, _, filenames in os.walk(directory):
                for filename in filenames:
                    if self.abort_flag:
                        self.ui_queue.put(("aborted",))
                        return
                    filepath = os.path.join(foldername, filename)
                    if is_cloud_placeholder(filepath):
                        continue
                    try:
                        size = os.path.getsize(filepath)
                    except OSError:
                        continue
                    size_groups.setdefault(size, []).append(filepath)
                    total_scanned += 1
                    self._emit_progress(
                        "indeterminate", 0, f"Memindai ukuran berkas... ({total_scanned})"
                    )

            if total_scanned == 0:
                self.ui_queue.put(("done", [], "Folder kosong.", "Folder kosong."))
                return

            size_candidates = [(size, paths) for size, paths in size_groups.items() if len(paths) > 1]
            if not size_candidates:
                self.ui_queue.put(
                    ("done", [], "Tidak ditemukan file duplikat.", "Tidak ditemukan file duplikat.")
                )
                return

            partial_targets = [(size, path) for size, paths in size_candidates for path in paths]
            p2_total = len(partial_targets)
            partial_groups = {}

            for i, (size, filepath) in enumerate(partial_targets):
                if self.abort_flag:
                    self.ui_queue.put(("aborted",))
                    return
                partial = self.hash_file(filepath, max_bytes=PARTIAL_HASH_BYTES)
                if partial:
                    partial_groups.setdefault((size, partial), []).append(filepath)
                pct = int(((i + 1) / p2_total) * 50)
                self._emit_progress("determinate", pct, f"Menyaring header... {pct}%")

            grouped_paths = []
            large_targets = []
            for (size, _), paths in partial_groups.items():
                if len(paths) <= 1:
                    continue
                if size <= PARTIAL_HASH_BYTES:
                    grouped_paths.append(paths)
                else:
                    large_targets.extend((size, path) for path in paths)

            if large_targets:
                p3_total = len(large_targets)
                full_groups = {}
                for i, (size, filepath) in enumerate(large_targets):
                    if self.abort_flag:
                        self.ui_queue.put(("aborted",))
                        return
                    filehash = self.hash_file(filepath)
                    if filehash:
                        full_groups.setdefault((size, filehash), []).append(filepath)
                    pct = 50 + int(((i + 1) / p3_total) * 50)
                    self._emit_progress("determinate", pct, f"Verifikasi hash... {pct}%")

                grouped_paths.extend(paths for paths in full_groups.values() if len(paths) > 1)

            self.duplicates = grouped_paths

            rows = []
            for group_idx, group_paths in enumerate(grouped_paths, start=1):
                group_tag = "grp_even" if group_idx % 2 == 0 else "grp_odd"
                for path in group_paths:
                    try:
                        stat = os.stat(path)
                        rows.append(
                            (
                                group_tag,
                                (
                                    "☐",
                                    f"#{group_idx}",
                                    os.path.basename(path),
                                    time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_ctime)),
                                    os.path.splitext(path)[1] or "-",
                                    f"{stat.st_size / 1024:.2f} KB",
                                    path,
                                ),
                            )
                        )
                    except OSError:
                        continue

            if not rows:
                self.ui_queue.put(
                    ("done", [], "Tidak ditemukan file duplikat.", "Tidak ditemukan file duplikat.")
                )
            else:
                summary = f"Ditemukan {len(rows)} file duplikat dalam {len(grouped_paths)} grup."
                self.ui_queue.put(("done", rows, summary, None))
        except Exception as exc:
            self.ui_queue.put(("done", [], f"Gagal memindai: {exc}", f"Terjadi kesalahan: {exc}"))

    def stop_process(self):
        if self.is_scanning:
            self.abort_flag = True
            self.progress_label.config(text="Menghentikan proses...")

    def toggle_selection(self, event):
        region = self.tree.identify("region", event.x, event.y)
        row_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if region != "cell" or not row_id or col != "#1":
            return

        current = self.tree.set(row_id, "selected")
        checked = current != "☑"
        self.tree.set(row_id, "selected", "☑" if checked else "☐")
        path = self.tree.set(row_id, "path")

        if checked:
            self.selected_files.add(path)
        else:
            self.selected_files.discard(path)
        self._update_selection_badge()

    def open_in_explorer(self, event):
        region = self.tree.identify("region", event.x, event.y)
        row_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if region != "cell" or not row_id or col == "#1":
            return
        path = self.tree.set(row_id, "path")
        if os.path.isfile(path):
            try:
                subprocess.run(["explorer", "/select,", os.path.normpath(path)], check=False)
            except Exception as e:
                messagebox.showerror("Gagal membuka", str(e))

    def confirm_delete(self):
        if self.is_scanning:
            messagebox.showinfo("Info", "Tunggu proses pemindaian selesai.")
            return

        to_delete = list(self.selected_files)
        if not to_delete:
            messagebox.showinfo("Info", "Tidak ada file yang dipilih untuk dihapus.")
            return

        if messagebox.askyesno("Konfirmasi", f"Apakah Anda yakin ingin menghapus {len(to_delete)} file?"):
            deleted = 0
            for path in to_delete:
                try:
                    os.remove(path)
                    deleted += 1
                except Exception:
                    continue
            messagebox.showinfo("Selesai", f"Berhasil menghapus {deleted} file.")
            self.find_duplicates()

    def restart_app(self):
        args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
        os.execl(sys.executable, sys.executable, *args)


if __name__ == "__main__":
    enable_dpi_awareness()
    root = tk.Tk()
    app = DuplicateFinderApp(root)
    root.mainloop()
