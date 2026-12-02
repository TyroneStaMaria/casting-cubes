"""Run the single-user toio mat calibration window."""

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np

from .calibration import Calibration, DEFAULT_BOUNDS, detect_markers, initial_corners, marker_dictionary
from .preview import LABELS, Preview
from .reference_marks import capture_marks

WINDOW = "#e8e0d3"
PANEL = "#faf6ee"
BORDER = "#b8ab95"
DIVIDER = "#dfd6c7"
TOGGLE_BG = "#f3ece0"
TEXT = "#2c2418"
MUTED = "#6e604b"

CONNECT_HELP = "Step 1: Select your phone camera and click Connect."
CALIBRATE_HELP = "Step 2: Click Mark cube positions… to record 4 visible mat crossings."
REVIEW_HELP = "Step 3: Check a cube position in Review Warp (click to pin), then click Save."
CUBE_VIEW_HELP = "Cube marks shown in cyan. Drag a mark to fine-tune, or switch to Review Warp."
MANUAL_BOX_HELP = "Manual box: drag each handle to its mat corner, or drag inside to move it."

EMPTY_TITLE = "Connect your phone camera"
EMPTY_HINT = (
    "1. Select a camera in the sidebar and click Connect.\n"
    "2. Click Mark cube positions… to record 4 mat crossings."
)
JSON_FILES = [("Calibration JSON", "*.json")]


def open_camera(index):
    backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
    return cv2.VideoCapture(index, backend)


def probe_cameras(results, active_index):
    available = []
    for index in range(6):
        if index == active_index:
            available.append(index)
            continue
        try:
            capture = open_camera(index)
        except cv2.error:
            continue
        try:
            if capture.isOpened():
                available.append(index)
        finally:
            capture.release()
    results.put(available)


class CalibrationApp:
    def __init__(self, root):
        self.root = root
        root.title("toio Mat Calibration")
        root.geometry("1180x760")
        root.minsize(980, 660)
        root.configure(bg=WINDOW)
        root.protocol("WM_DELETE_WINDOW", self.close)

        # Lazily created only if the user explicitly enables optional ArUco detection.
        self.detector = None
        self.capture = None
        self.capture_index = None
        self.poll_job = None
        self.read_failures = 0
        self.frame = None
        self.frame_camera = None
        self.markers = {}
        self.corners = None
        self.corner_size = None
        self.corner_camera = None
        self.measured_xy = None
        self.selected = None
        self.reviewing = False
        self.dirty = False
        self.updating_bounds = False
        self.bounds_expanded = False
        self.optional_expanded = False
        self.current = None
        self.path = Path(__file__).resolve().with_name("calibration.json")
        self.scan_results = queue.Queue()

        self.camera_var = tk.StringVar(root, value="0")
        self.camera_info = tk.StringVar(root, value="Enter a camera index or click Refresh.")
        self.frozen = tk.BooleanVar(root)
        self.aruco_enabled = tk.BooleanVar(root, value=False)
        self.status = tk.StringVar(root, value=CONNECT_HELP)
        self.probe = tk.StringVar(root)
        self.bounds = [tk.StringVar(root, value=f"{number:g}") for number in DEFAULT_BOUNDS]

        self.build()
        self.update_controls()
        self.bind_keys()

    def build(self):
        outer = tk.Frame(self.root, bg=WINDOW)
        outer.pack(fill="both", expand=True, padx=12, pady=12)

        status = tk.Frame(outer, bg="#f5f1e8", highlightbackground=BORDER, highlightthickness=1)
        status.pack(side="bottom", fill="x", pady=(10, 0))
        tk.Label(
            status,
            textvariable=self.status,
            bg="#f5f1e8",
            fg=TEXT,
            font=("Helvetica", 11),
        ).pack(side="left", padx=10, pady=5)
        tk.Label(
            status,
            textvariable=self.probe,
            bg="#f5f1e8",
            fg=MUTED,
            font=("Menlo", 10),
        ).pack(side="right", padx=10, pady=5)

        sidebar_shell = tk.Frame(
            outer,
            bg=PANEL,
            width=332,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        sidebar_shell.pack(side="right", fill="y", padx=(12, 0))
        sidebar_shell.pack_propagate(False)

        self.sidebar_canvas = tk.Canvas(
            sidebar_shell,
            bg=PANEL,
            highlightthickness=0,
            bd=0,
        )
        self.sidebar_scrollbar = ttk.Scrollbar(
            sidebar_shell,
            orient="vertical",
            command=self.sidebar_canvas.yview,
        )
        self.sidebar_canvas.configure(yscrollcommand=self.sidebar_scrollbar.set)
        self.sidebar_canvas.pack(side="left", fill="both", expand=True)

        sidebar = tk.Frame(self.sidebar_canvas, bg=PANEL)
        self.sidebar_window = self.sidebar_canvas.create_window((0, 0), window=sidebar, anchor="nw")
        sidebar.bind("<Configure>", self.sync_sidebar_scroll)
        self.sidebar_canvas.bind("<Configure>", self.sync_sidebar_width)

        main = tk.Frame(outer, bg=WINDOW)
        main.pack(side="left", fill="both", expand=True)

        modes = tk.Frame(main, bg=WINDOW)
        modes.pack(fill="x", pady=(0, 7))
        self.edit_button = ttk.Button(
            modes,
            text="Camera View",
            command=lambda: self.set_review(False),
        )
        self.edit_button.pack(side="left", padx=(0, 4))
        self.review_button = ttk.Button(
            modes,
            text="Review Warp",
            command=lambda: self.set_review(True),
        )
        self.review_button.pack(side="left")
        self.mode_help = tk.Label(modes, bg=WINDOW, fg=MUTED, font=("Helvetica", 10, "bold"))
        self.mode_help.pack(side="right", padx=4)

        self.preview = Preview(
            main,
            self.edit_corners,
            self.select_corner,
            self.show_probe,
            empty_title=EMPTY_TITLE,
            empty_hint=EMPTY_HINT,
        )
        self.preview.pack(fill="both", expand=True)

        # --- Step 1: Connect Phone Camera ---
        section = self.section(sidebar, "1. Connect Phone Camera")
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x")
        self.camera_list = ttk.Combobox(row, textvariable=self.camera_var, width=16)
        self.camera_list.pack(side="left", fill="x", expand=True)
        self.refresh_button = ttk.Button(row, text="Refresh", command=self.refresh_cameras)
        self.refresh_button.pack(side="right", padx=(4, 0))
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(5, 0))
        self.connect_button = ttk.Button(row, text="Connect", command=self.toggle_camera)
        self.connect_button.pack(side="left")
        self.freeze_button = ttk.Checkbutton(
            row,
            text="Freeze Frame",
            variable=self.frozen,
            command=self.toggle_freeze,
        )
        self.freeze_button.pack(side="left", padx=(8, 0))
        self.label(section, variable=self.camera_info, small=True).pack(anchor="w", pady=(4, 0))

        # --- Step 2: Cube Calibration (Default) ---
        section = self.section(sidebar, "2. Calibrate with Cube (Default)")
        self.label(
            section,
            "Place a cube on 4 visible mat crossings (TL → TR → BR → BL), "
            "read its toio X and Y, then click each crossing.",
            small=True,
            wraplength=296,
        ).pack(anchor="w")
        self.mark_button = ttk.Button(
            section,
            text="Mark cube positions…",
            command=self.mark_cube_positions,
        )
        self.mark_button.pack(fill="x", pady=(6, 4))
        self.calibration_badge = tk.Label(
            section,
            anchor="w",
            padx=8,
            pady=4,
            font=("Helvetica", 10, "bold"),
            highlightthickness=1,
        )
        self.calibration_badge.pack(fill="x")
        self.measured_grid_frame = tk.Frame(section, bg=PANEL)
        self.measured_labels = self.corner_grid(self.measured_grid_frame)

        # --- Step 3: Review & Save ---
        section = self.section(sidebar, "3. Review & Save")
        self.label(
            section,
            "Check mapped toio coordinates in Review Warp, then save.",
            small=True,
            wraplength=296,
        ).pack(anchor="w")
        self.file_label = tk.Label(section, bg=PANEL, fg=MUTED, font=("Menlo", 10))
        self.file_label.pack(anchor="w", pady=(4, 0))
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(4, 0))
        self.save_button = ttk.Button(row, text="Save", command=self.save)
        self.save_button.pack(side="left")
        ttk.Button(row, text="Load…", command=self.load).pack(side="left", padx=4)
        self.save_as_button = ttk.Button(row, text="Save As…", command=self.save_as)
        self.save_as_button.pack(side="left")

        # --- Collapsible: Mat Bounds (toio) ---
        self.bounds_toggle, self.bounds_body = self.collapsible_section(
            sidebar,
            "Mat Bounds (toio)",
            self.toggle_bounds_section,
        )
        self.label(
            self.bounds_body,
            "Coordinate range displayed in Review Warp.",
            small=True,
        ).pack(anchor="w", pady=(0, 4))
        fields = tk.Frame(self.bounds_body, bg=PANEL)
        fields.pack(fill="x")
        for name, index in (("X min", 0), ("X max", 2), ("Y min", 1), ("Y max", 3)):
            r, c = index % 2, (index // 2) * 2
            self.label(fields, name).grid(row=r, column=c, sticky="w", padx=(0, 6))
            ttk.Entry(fields, textvariable=self.bounds[index], width=8).grid(
                row=r,
                column=c + 1,
                sticky="w",
                padx=(0, 10),
                pady=1,
            )
            self.bounds[index].trace_add("write", self.bounds_changed)
        row = tk.Frame(self.bounds_body, bg=PANEL)
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(
            row,
            text="Reset 45–455",
            command=lambda: self.set_bounds(DEFAULT_BOUNDS, edited=True),
        ).pack(side="left")
        self.bounds_error = self.label(row, small=True)
        self.bounds_error.configure(anchor="w", padx=0, pady=0)

        # --- Collapsible: Optional Manual Box & ArUco ---
        self.optional_toggle, self.optional_body = self.collapsible_section(
            sidebar,
            "Optional: Manual Box & ArUco",
            self.toggle_optional_section,
        )

        # Manual Mat Box subsection
        tk.Label(
            self.optional_body,
            text="Manual Mat Box",
            bg=PANEL,
            fg=TEXT,
            font=("Helvetica", 10, "bold"),
        ).pack(anchor="w")
        self.label(
            self.optional_body,
            "Fallback: drag 4 mat corners in the camera image instead of cube marks.",
            small=True,
            wraplength=296,
        ).pack(anchor="w", pady=(1, 3))
        self.corner_labels = self.corner_grid(self.optional_body, interactive=True)
        row = tk.Frame(self.optional_body, bg=PANEL)
        row.pack(fill="x", pady=(4, 0))
        self.label(row, "Arrows: 1 px · Shift: 10 px", small=True).pack(side="left")
        self.manual_box_button = ttk.Button(
            row,
            text="Place Manual Box",
            command=self.place_or_reset_box,
        )
        self.manual_box_button.pack(side="right")

        tk.Frame(self.optional_body, height=1, bg=DIVIDER).pack(fill="x", pady=8)

        # Optional ArUco subsection
        tk.Label(
            self.optional_body,
            text="ArUco Markers (Optional)",
            bg=PANEL,
            fg=TEXT,
            font=("Helvetica", 10, "bold"),
        ).pack(anchor="w")
        self.aruco_check = ttk.Checkbutton(
            self.optional_body,
            text="Detect ArUco markers (DICT_4X4_50)",
            variable=self.aruco_enabled,
            command=self.toggle_aruco,
        )
        self.aruco_check.pack(anchor="w", pady=(3, 2))
        self.aruco_off_note = self.label(
            self.optional_body,
            "Off by default — no marker detection runs unless enabled.",
            small=True,
            wraplength=296,
        )
        self.aruco_off_note.pack(anchor="w")

        self.aruco_active_frame = tk.Frame(self.optional_body, bg=PANEL)
        self.label(
            self.aruco_active_frame,
            "Place IDs 0–3 clockwise outside the mat corners.",
            small=True,
        ).pack(anchor="w")
        self.marker_labels = self.corner_grid(self.aruco_active_frame)
        row = tk.Frame(self.aruco_active_frame, bg=PANEL)
        row.pack(fill="x", pady=(4, 0))
        self.marker_info = self.label(row, small=True)
        self.marker_info.pack(side="left")
        self.fit_button = ttk.Button(row, text="Fit Box to Markers", command=self.fit_box)
        self.fit_button.pack(side="right")
        # Handle wheel events on the control under the pointer, including entries.
        scroll_tag = f"CalibrationSidebar-{id(self)}"
        widgets = [sidebar_shell]
        while widgets:
            widget = widgets.pop()
            widget.bindtags((scroll_tag, *widget.bindtags()))
            widgets.extend(widget.winfo_children())
        self.root.bind_class(scroll_tag, "<MouseWheel>", self.scroll_sidebar)
        if int(self.root.tk.call("package", "provide", "Tk").split(".")[0]) >= 9:
            self.root.bind_class(scroll_tag, "<TouchpadScroll>", self.scroll_sidebar_precise)
        if self.root.tk.call("tk", "windowingsystem") == "x11":
            for button, pixels in ((4, -40), (5, 40)):
                self.root.bind_class(scroll_tag, f"<Button-{button}>",
                                     lambda event, step=pixels: self.scroll_sidebar_pixels(step))

    def scroll_sidebar(self, event):
        factor = 4 if sys.platform == "darwin" else 40 / 120
        return self.scroll_sidebar_pixels(-event.delta * factor)

    def scroll_sidebar_precise(self, event):
        _, dy = self.root.tk.splitlist(self.root.tk.call("tk::PreciseScrollDeltas", event.delta))
        return self.scroll_sidebar_pixels(-int(dy))

    def scroll_sidebar_pixels(self, pixels):
        bbox = self.sidebar_canvas.bbox(self.sidebar_window)
        if bbox and bbox[3] > self.sidebar_canvas.winfo_height():
            top, _ = self.sidebar_canvas.yview()
            self.sidebar_canvas.yview_moveto(top + pixels / (bbox[3] - bbox[1]))
        return "break"

    def sync_sidebar_width(self, event):
        self.sidebar_canvas.itemconfigure(self.sidebar_window, width=event.width)
        self.sync_sidebar_scroll()

    def sync_sidebar_scroll(self, _event=None):
        bbox = self.sidebar_canvas.bbox("all")
        if not bbox:
            return
        self.sidebar_canvas.configure(scrollregion=bbox)
        needs_scroll = bbox[3] > self.sidebar_canvas.winfo_height() + 2
        if needs_scroll:
            if not self.sidebar_scrollbar.winfo_ismapped():
                self.sidebar_scrollbar.pack(side="right", fill="y", before=self.sidebar_canvas)
        else:
            if self.sidebar_scrollbar.winfo_ismapped():
                self.sidebar_scrollbar.pack_forget()
            self.sidebar_canvas.yview_moveto(0)

    @staticmethod
    def label(parent, text="", *, variable=None, small=False, wraplength=0):
        kwargs = {
            "text": text,
            "textvariable": variable,
            "justify": "left",
            "bg": PANEL,
            "fg": MUTED if small else TEXT,
            "font": ("Helvetica", 10 if small else 11),
        }
        if wraplength:
            kwargs["wraplength"] = wraplength
        return tk.Label(parent, **kwargs)

    @staticmethod
    def section(sidebar, title):
        section = tk.Frame(sidebar, bg=PANEL, padx=12, pady=8)
        section.pack(fill="x")
        tk.Label(
            section,
            text=title,
            bg=PANEL,
            fg=TEXT,
            font=("Helvetica", 11, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        tk.Frame(sidebar, height=1, bg=DIVIDER).pack(fill="x")
        return section

    @staticmethod
    def collapsible_section(sidebar, title, command):
        container = tk.Frame(sidebar, bg=PANEL)
        container.pack(fill="x")
        header = tk.Label(
            container,
            text=f"▸ {title}",
            anchor="w",
            bg=TOGGLE_BG,
            fg=TEXT,
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Helvetica", 10, "bold"),
        )
        header.pack(fill="x")
        header.bind("<Button-1>", lambda _event: command())
        body = tk.Frame(container, bg=PANEL, padx=12, pady=8)
        tk.Frame(sidebar, height=1, bg=DIVIDER).pack(fill="x")
        return header, body

    def corner_grid(self, section, *, interactive=False):
        grid = tk.Frame(section, bg=PANEL)
        grid.pack(fill="x", pady=(3, 0))
        labels = []
        for index, (row, col) in enumerate(((0, 0), (0, 1), (1, 1), (1, 0))):
            label = tk.Label(
                grid,
                anchor="w",
                padx=6,
                pady=2,
                bg=PANEL,
                fg=TEXT,
                font=("Menlo", 10),
                highlightthickness=1,
            )
            label.grid(row=row, column=col, sticky="ew", padx=(0, 4), pady=(0, 3))
            grid.columnconfigure(col, weight=1, uniform="corners")
            if interactive:
                label.bind("<Button-1>", lambda _event, i=index: self.select_corner(i))
            labels.append(label)
        return labels

    def toggle_bounds_section(self):
        self.set_bounds_expanded(not self.bounds_expanded)

    def set_bounds_expanded(self, expanded):
        self.bounds_expanded = expanded
        if expanded:
            self.bounds_body.pack(fill="x")
        else:
            self.bounds_body.pack_forget()
        self.update_collapsible_headers()
        self.root.after_idle(self.sync_sidebar_scroll)

    def toggle_optional_section(self):
        self.set_optional_expanded(not self.optional_expanded)

    def set_optional_expanded(self, expanded):
        self.optional_expanded = expanded
        if expanded:
            self.optional_body.pack(fill="x")
        else:
            self.optional_body.pack_forget()
        self.update_collapsible_headers()
        self.root.after_idle(self.sync_sidebar_scroll)

    def update_collapsible_headers(self):
        bounds_text = self.format_bounds_summary()
        if self.bounds_expanded:
            self.bounds_toggle.configure(text="▾ Mat Bounds (toio)")
        else:
            self.bounds_toggle.configure(text=f"▸ Mat Bounds (toio: {bounds_text})")

        suffixes = []
        if not self.optional_expanded:
            if self.corners is not None and self.measured_xy is None:
                suffixes.append("Box active")
            if self.aruco_enabled.get():
                suffixes.append("ArUco on")
        suffix = f" · {', '.join(suffixes)}" if suffixes else ""
        arrow = "▾" if self.optional_expanded else "▸"
        self.optional_toggle.configure(text=f"{arrow} Optional: Manual Box & ArUco{suffix}")

    def format_bounds_summary(self):
        try:
            x_min, y_min, x_max, y_max = (float(value.get()) for value in self.bounds)
        except ValueError:
            return "invalid"
        if x_min == y_min and x_max == y_max:
            return f"{x_min:g}–{x_max:g}"
        return f"X {x_min:g}–{x_max:g}, Y {y_min:g}–{y_max:g}"

    def get_detector(self):
        if self.detector is None:
            self.detector = cv2.aruco.ArucoDetector(marker_dictionary())
        return self.detector

    def toggle_aruco(self):
        if self.aruco_enabled.get():
            if self.frame is not None:
                self.markers = detect_markers(self.get_detector(), self.frame)
            else:
                self.markers = {}
        else:
            self.markers = {}
        self.update_controls()
        self.render()
        self.root.after_idle(self.sync_sidebar_scroll)

    def bind_keys(self):
        for key in ("<Command-s>", "<Control-s>"):
            self.root.bind(key, lambda _event: self.save())
        for key in ("<Command-o>", "<Control-o>"):
            self.root.bind(key, lambda _event: self.load())
        self.root.bind("<Escape>", self.preview.clear_probe)
        self.root.bind("<KeyPress>", self.keyboard_edit)

    def keyboard_edit(self, event):
        if isinstance(event.widget, (ttk.Entry, tk.Entry)) or event.state & (4 | 8 | 16):
            return
        if event.keysym == "space" and self.capture is not None:
            self.frozen.set(not self.frozen.get())
            self.toggle_freeze()
            return "break"
        if event.keysym.lower() == "r":
            self.set_review(not self.reviewing)
            return "break"
        if self.corners is None or self.reviewing or self.frame is None:
            return
        if event.keysym in ("1", "2", "3", "4"):
            self.select_corner(int(event.keysym) - 1)
            return "break"
        if event.keysym == "Tab" and event.widget is self.preview:
            self.select_corner(0 if self.selected is None else (self.selected + 1) % 4)
            return "break"
        shifts = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}
        if self.selected is not None and event.keysym in shifts:
            corners = self.corners.copy()
            delta = np.array(shifts[event.keysym]) * (10 if event.state & 1 else 1)
            corners[self.selected] = np.clip(
                corners[self.selected] + delta,
                0,
                np.array(self.frame_size()) - 1,
            )
            self.edit_corners(corners)
            return "break"

    def frame_size(self):
        height, width = self.frame.shape[:2]
        return width, height

    def refresh_cameras(self):
        self.refresh_button.state(["disabled"])
        self.connect_button.state(["disabled"])
        self.status.set("Looking for cameras at indices 0–5.")
        threading.Thread(
            target=probe_cameras,
            args=(self.scan_results, self.capture_index),
            daemon=True,
        ).start()
        self.root.after(80, self.finish_refresh)

    def finish_refresh(self):
        try:
            indices = self.scan_results.get_nowait()
        except queue.Empty:
            self.root.after(80, self.finish_refresh)
            return
        self.camera_list.configure(values=[f"{i} — Camera {i}" for i in indices])
        self.refresh_button.state(["!disabled"])
        self.connect_button.state(["!disabled"])
        self.status.set(
            CONNECT_HELP
            if indices
            else "No camera found at indices 0–5. You can enter another index."
        )

    def toggle_camera(self):
        if self.capture is not None:
            self.stop_camera()
            self.status.set("Camera disconnected. The last frame stays available.")
            self.update_controls()
            return
        try:
            index = int(self.camera_var.get().split("—")[0].strip())
            if index < 0:
                raise ValueError
        except ValueError:
            self.status.set("Enter a camera index of 0 or more.")
            return
        try:
            capture = open_camera(index)
        except cv2.error:
            capture = None
        if capture is None or not capture.isOpened():
            if capture is not None:
                capture.release()
            self.status.set(
                f"Could not open camera {index}. Check camera permissions or try another index."
            )
            return
        self.capture = capture
        self.capture_index = index
        self.camera_var.set(f"{index} — Camera {index}")
        if self.corners is None:
            self.status.set(CALIBRATE_HELP)
        elif self.reviewing:
            self.status.set(REVIEW_HELP)
        elif self.measured_xy is not None:
            self.status.set(CUBE_VIEW_HELP)
        else:
            self.status.set(MANUAL_BOX_HELP)
        self.update_controls()
        self.poll_camera()

    def poll_camera(self):
        self.poll_job = None
        if self.capture is None or self.frozen.get():
            return
        try:
            ok, frame = self.capture.read()
        except cv2.error:
            ok, frame = False, None
        if ok and frame is not None and min(frame.shape[:2]) >= 2:
            self.read_failures = 0
            self.accept_frame(frame, self.capture_index)
        else:
            self.read_failures += 1
            if self.read_failures >= 3:
                self.stop_camera()
                self.status.set("Camera feed lost. Click Connect to try again.")
                self.update_controls()
                return
        self.poll_job = self.root.after(33, self.poll_camera)

    def stop_camera(self):
        if self.poll_job is not None:
            self.root.after_cancel(self.poll_job)
            self.poll_job = None
        if self.capture is not None:
            self.capture.release()
            self.capture = None
        self.capture_index = None
        self.read_failures = 0
        self.frozen.set(False)

    def toggle_freeze(self):
        if self.capture is None:
            return
        if self.frozen.get():
            if self.poll_job is not None:
                self.root.after_cancel(self.poll_job)
                self.poll_job = None
        else:
            self.poll_camera()
        self.update_controls()

    def accept_frame(self, frame, index):
        had_frame = self.frame is not None
        self.frame = frame
        self.frame_camera = index
        if self.aruco_enabled.get():
            self.markers = detect_markers(self.get_detector(), frame)
        elif self.markers:
            self.markers = {}
        self.apply_frame_size(had_frame=had_frame)
        self.update_controls()
        self.render()

    def apply_frame_size(self, *, had_frame=False):
        size = self.frame_size()
        if self.corners is None:
            self.reviewing = False
            self.corner_size = None
            self.corner_camera = None
            if not had_frame:
                self.status.set(CALIBRATE_HELP)
            return

        if self.corner_camera != self.frame_camera:
            # Switching to a different camera resets to uncalibrated instead of placing a placeholder box.
            self.measured_xy = None
            self.corners = None
            self.selected = None
            self.preview.selected = None
            self.corner_size = None
            self.corner_camera = None
            self.reviewing = False
            self.dirty = False
            self.status.set(
                f"Connected Camera {self.frame_camera}. {CALIBRATE_HELP}"
            )
            return

        if self.corner_size is not None and self.corner_size != size:
            previous = self.corner_size
            self.corners *= (np.array(size) - 1) / (np.array(previous) - 1)
            self.reviewing = False
            self.dirty = True
            self.status.set(
                f"Calibration scaled from {previous[0]}×{previous[1]} to {size[0]}×{size[1]}. "
                "Review before saving."
            )
        self.corner_size = size
        self.corner_camera = self.frame_camera

    def set_review(self, reviewing):
        if reviewing and self.current is None:
            return
        self.reviewing = reviewing
        if reviewing:
            self.status.set(REVIEW_HELP)
        elif self.corners is None:
            self.status.set(CALIBRATE_HELP if self.frame is not None else CONNECT_HELP)
        elif self.measured_xy is not None:
            self.status.set(CUBE_VIEW_HELP)
        else:
            self.status.set(MANUAL_BOX_HELP)
        self.probe.set("")
        self.update_controls()
        self.render()

    def render(self):
        if self.reviewing and self.current is not None:
            self.preview.show(
                self.current.rectified_preview(self.frame),
                calibration=self.current,
            )
        else:
            hint = None
            if self.frame is not None and self.corners is None:
                hint = "Camera live — click Mark cube positions… to calibrate"
            self.preview.show(
                self.frame,
                markers=self.markers if self.aruco_enabled.get() else {},
                corners=self.corners if self.frame is not None else None,
                measured_xy=self.measured_xy if self.frame is not None else None,
                hint=hint,
            )

    def edit_corners(self, corners):
        if self.corners is None or np.array_equal(self.corners, corners):
            return
        self.corners = corners
        self.preview.corners = corners
        self.dirty = True
        self.update_controls()
        self.preview.draw_overlay()

    def mark_cube_positions(self):
        if self.frame is None or self.validate_bounds():
            return
        if self.capture is not None and self.frozen.get():
            self.frozen.set(False)
            self.toggle_freeze()
        result = capture_marks(self)
        if result is not None:
            self.measured_xy = result.measured_xy
            self.corners = np.asarray(result.corners, dtype=float)
            self.corner_size = result.frame_size
            self.corner_camera = result.camera_index
            self.selected = None
            self.preview.selected = None
            self.dirty = True
            self.update_controls()
            self.set_review(True)
            self.status.set(REVIEW_HELP)

    def fit_box(self):
        if not self.aruco_enabled.get() or self.frame is None or len(self.markers) != 4:
            return
        self.measured_xy = None
        self.corners = initial_corners(self.markers, self.frame_size())
        self.corner_size = self.frame_size()
        self.corner_camera = self.frame_camera
        self.selected = None
        self.preview.selected = None
        self.dirty = True
        self.reviewing = False
        self.status.set(
            "Fitted manual box to markers. Drag each handle to its mat corner, then review and save."
        )
        self.update_controls()
        self.render()

    def place_or_reset_box(self):
        if self.frame is None:
            return
        self.measured_xy = None
        self.corners = initial_corners({}, self.frame_size())
        self.corner_size = self.frame_size()
        self.corner_camera = self.frame_camera
        self.selected = None
        self.preview.selected = None
        self.dirty = True
        self.reviewing = False
        self.status.set(MANUAL_BOX_HELP)
        self.update_controls()
        self.render()

    reset_box = place_or_reset_box

    def select_corner(self, index):
        if self.frame is None or self.corners is None:
            return
        if self.reviewing:
            self.set_review(False)
        self.selected = index
        self.preview.selected = index
        self.preview.focus_set()
        self.update_controls()
        self.preview.draw_overlay()

    def show_probe(self, payload):
        if isinstance(payload, str):
            self.probe.set(payload)
            return
        x, y = payload
        message = f"Pixel ({x:.0f}, {y:.0f})"
        if self.current is not None:
            mx, my = self.current.map_points([payload])[0]
            x_min, y_min, x_max, y_max = self.current.bounds
            if x_min <= mx <= x_max and y_min <= my <= y_max:
                message += f"  →  Mat ({mx:.1f}, {my:.1f})"
        self.probe.set(message)

    def set_bounds(self, values, *, edited=False):
        self.updating_bounds = True
        for variable, value in zip(self.bounds, values):
            variable.set(str(value).removesuffix(".0"))
        self.updating_bounds = False
        if edited:
            self.bounds_changed()

    def bounds_changed(self, *_):
        if self.updating_bounds:
            return
        if self.corners is not None:
            self.dirty = True
        self.update_controls()
        self.render()

    def validate_bounds(self):
        try:
            x_min, y_min, x_max, y_max = bounds = tuple(float(value.get()) for value in self.bounds)
        except ValueError:
            return "Enter numbers."
        spans = (x_max - x_min, y_max - y_min)
        if not np.isfinite((*bounds, *spans)).all() or min(spans) <= 0:
            return "Max must exceed min."
        return ""

    def validate(self):
        self.current = None
        error = self.validate_bounds()
        if error:
            return error
        bounds = tuple(float(value.get()) for value in self.bounds)
        if self.frame is not None and self.corners is not None:
            try:
                self.current = Calibration(
                    self.frame_camera,
                    self.frame_size(),
                    tuple(tuple(map(float, point)) for point in self.corners),
                    bounds,
                    self.measured_xy,
                )
            except ValueError:
                pass
        return ""

    def update_controls(self):
        error = self.validate()
        if error:
            self.bounds_error.configure(text=error, fg="#b91c1c")
            self.bounds_error.pack(side="left", padx=(6, 0))
            if not self.bounds_expanded:
                self.set_bounds_expanded(True)
        else:
            self.bounds_error.pack_forget()

        if self.current is None and self.reviewing:
            self.reviewing = False
            if error:
                self.status.set("Fix the Mat Bounds values before reviewing or saving.")
            else:
                self.status.set(CALIBRATE_HELP if self.frame is not None else CONNECT_HELP)

        has_calibration = self.corners is not None
        is_cube = self.measured_xy is not None
        view_name = "Warped view" if self.reviewing else "Camera view"
        if not has_calibration:
            self.mode_help.configure(text="Not calibrated", fg=MUTED)
        elif is_cube:
            self.mode_help.configure(text=f"Cube calibration · {view_name}", fg="#1b5e36")
        else:
            self.mode_help.configure(text=f"Manual box · {view_name}", fg="#92400e")

        self.edit_button.state(["!disabled" if self.reviewing else "disabled"])
        self.review_button.state(["!disabled" if self.current and not self.reviewing else "disabled"])
        for button in (self.save_button, self.save_as_button):
            button.state(["!disabled" if self.current else "disabled"])

        connected = self.capture is not None
        self.mark_button.state(["!disabled" if self.frame is not None and not error else "disabled"])
        self.connect_button.configure(text="Disconnect" if connected else "Connect")
        self.freeze_button.state(["!disabled" if connected and self.frame is not None else "disabled"])
        self.camera_list.state(["disabled" if connected else "!disabled"])

        if self.frame is not None:
            width, height = self.frame_size()
            state = "Frozen" if self.frozen.get() else "Live" if connected else "Last frame"
            self.camera_info.set(f"{width}×{height} · {state}")
        elif connected:
            self.camera_info.set("Waiting for a frame.")
        else:
            self.camera_info.set("Enter a camera index or click Refresh.")

        # Step 2 calibration summary
        if is_cube:
            badge_text = (
                "✓ 4 cube positions recorded (unsaved)"
                if self.dirty
                else "✓ 4 cube positions active"
            )
            self.calibration_badge.configure(
                text=badge_text,
                fg="#1b5e36",
                bg="#e3f3e8",
                highlightbackground="#9fd0b0",
            )
            for index, label in enumerate(self.measured_labels):
                mx, my = self.measured_xy[index]
                label.configure(
                    text=f"{LABELS[index]}: {mx:g}, {my:g}",
                    fg=TEXT,
                    bg=PANEL,
                    highlightbackground=DIVIDER,
                )
            if not self.measured_grid_frame.winfo_ismapped():
                self.measured_grid_frame.pack(fill="x", pady=(4, 0))
        elif has_calibration:
            self.calibration_badge.configure(
                text="Manual mat box active (optional fallback)",
                fg="#92400e",
                bg="#fef3c7",
                highlightbackground="#f59e0b",
            )
            if self.measured_grid_frame.winfo_ismapped():
                self.measured_grid_frame.pack_forget()
        else:
            self.calibration_badge.configure(
                text="Not calibrated yet",
                fg=MUTED,
                bg="#f1eadc",
                highlightbackground=DIVIDER,
            )
            if self.measured_grid_frame.winfo_ismapped():
                self.measured_grid_frame.pack_forget()

        # Optional Manual Box controls
        is_manual_box = has_calibration and not is_cube
        self.manual_box_button.configure(text="Reset Box" if is_manual_box else "Place Manual Box")
        self.manual_box_button.state(["!disabled" if self.frame is not None else "disabled"])
        for index, corner_label in enumerate(self.corner_labels):
            point = (
                "—"
                if self.corners is None
                else ", ".join(f"{value:.0f}" for value in self.corners[index])
            )
            corner_label.configure(
                text=f"{LABELS[index]}: {point}",
                highlightbackground=DIVIDER,
                bg="#efe4d2" if self.selected == index else PANEL,
            )

        # Optional ArUco controls
        aruco_on = self.aruco_enabled.get()
        if aruco_on:
            self.aruco_off_note.pack_forget()
            if not self.aruco_active_frame.winfo_ismapped():
                self.aruco_active_frame.pack(fill="x", pady=(2, 0))
        else:
            self.aruco_active_frame.pack_forget()
            if not self.aruco_off_note.winfo_ismapped():
                self.aruco_off_note.pack(anchor="w")

        self.fit_button.state(
            ["!disabled" if aruco_on and self.frame is not None and len(self.markers) == 4 else "disabled"]
        )
        count = len(self.markers)
        marker_status = f"{count}/4 markers detected" if self.frame is not None else "No camera frame"
        self.marker_info.configure(text=marker_status, fg="#1b5e36" if count == 4 else MUTED)
        for index, marker_label in enumerate(self.marker_labels):
            found = index in self.markers
            fg, bg, border = (
                ("#1b5e36", "#e3f3e8", "#9fd0b0")
                if found
                else ("#8a3b32", "#f7e9e7", "#dfb6b1")
            )
            marker_label.configure(
                text=f"{'●' if found else '○'} ID {index} · {LABELS[index]}",
                fg=fg,
                bg=bg,
                highlightbackground=border,
            )

        name = self.path.name
        if len(name) > 31:
            name = name[:19] + "…" + name[-11:]
        self.file_label.configure(text=name + ("*" if self.dirty else ""))
        self.update_collapsible_headers()

    def save_as(self):
        if self.current is None:
            return False
        path = filedialog.asksaveasfilename(
            parent=self.root,
            initialdir=self.path.parent,
            initialfile=self.path.name,
            filetypes=JSON_FILES,
            defaultextension=".json",
        )
        return bool(path) and self.save(Path(path))

    def save(self, path=None):
        if self.current is None:
            self.status.set("Click Mark cube positions… (or place a Manual Box) before saving.")
            return False
        path = path or self.path
        try:
            self.current.save(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save calibration", str(error), parent=self.root)
            return False
        self.path = path
        self.dirty = False
        self.update_controls()
        kind = "cube calibration" if self.current.measured_xy is not None else "manual box"
        self.status.set(f"Saved {path.name} ({kind}).")
        return True

    def load(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            initialdir=self.path.parent,
            filetypes=JSON_FILES,
        )
        if not path:
            return
        if self.dirty and not messagebox.askyesno(
            "Load Calibration",
            "Discard unsaved calibration changes?",
            parent=self.root,
        ):
            return
        try:
            calibration = Calibration.load(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not load calibration", str(error), parent=self.root)
            return

        self.path = Path(path)
        self.camera_var.set(f"{calibration.camera_index} — Camera {calibration.camera_index}")
        self.measured_xy = calibration.measured_xy
        self.set_bounds(calibration.bounds)
        self.corners = np.array(calibration.corners, dtype=float)
        self.corner_size = calibration.frame_size
        self.corner_camera = calibration.camera_index
        self.selected = None
        self.preview.selected = None
        self.dirty = False
        self.reviewing = False
        if calibration.measured_xy is None:
            self.set_optional_expanded(True)

        kind = "cube calibration" if calibration.measured_xy is not None else "manual box"
        self.status.set(f"Loaded {self.path.name} ({kind}).")
        if self.capture is not None and self.capture_index != self.corner_camera:
            self.stop_camera()
        if self.frame is not None:
            if self.frame_camera == self.corner_camera:
                self.apply_frame_size(had_frame=True)
            else:
                self.frame = None
                self.frame_camera = None
                self.markers = {}
                self.status.set(f"Loaded {self.path.name} ({kind}). Click Connect to view it.")
        else:
            self.status.set(f"Loaded {self.path.name} ({kind}). Click Connect to view it.")
        self.update_controls()
        self.render()

    def close(self):
        if self.dirty:
            decision = messagebox.askyesnocancel(
                "Close Calibration",
                "Save your changes before you close?",
                parent=self.root,
            )
            if decision is None or (decision and not self.save()):
                return
        self.stop_camera()
        self.root.destroy()


def main():
    root = tk.Tk()
    CalibrationApp(root)
    root.mainloop()
