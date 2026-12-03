import sys
import tkinter as tk
from tkinter import ttk

from ..vision.calibration import DEFAULT_BOUNDS
from .preview import Preview

WINDOW = "#e8e0d3"
PANEL = "#faf6ee"
BORDER = "#b8ab95"
DIVIDER = "#dfd6c7"
TOGGLE_BG = "#f3ece0"
TEXT = "#2c2418"
MUTED = "#6e604b"

EMPTY_TITLE = "Connect your phone camera"
EMPTY_HINT = (
    "1. Select a camera in the sidebar and click Connect.\n"
    "2. Click Mark cube positions… to record 4 mat crossings."
)


class CalibrationLayout:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        outer = tk.Frame(self.root, bg=WINDOW)
        outer.pack(fill="both", expand=True, padx=12, pady=12)

        status = tk.Frame(outer, bg="#f5f1e8", highlightbackground=BORDER, highlightthickness=1)
        status.pack(side="bottom", fill="x", pady=(10, 0))
        tk.Label(
            status,
            textvariable=self.app.status,
            bg="#f5f1e8",
            fg=TEXT,
            font=("Helvetica", 11),
        ).pack(side="left", padx=10, pady=5)
        tk.Label(
            status,
            textvariable=self.app.probe,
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
            command=lambda: self.app.set_review(False),
        )
        self.edit_button.pack(side="left", padx=(0, 4))
        self.review_button = ttk.Button(
            modes,
            text="Review Warp",
            command=lambda: self.app.set_review(True),
        )
        self.review_button.pack(side="left")
        self.mode_help = tk.Label(modes, bg=WINDOW, fg=MUTED, font=("Helvetica", 10, "bold"))
        self.mode_help.pack(side="right", padx=4)

        self.preview = Preview(
            main,
            self.app.edit_corners,
            self.app.select_corner,
            self.app.show_probe,
            empty_title=EMPTY_TITLE,
            empty_hint=EMPTY_HINT,
        )
        self.preview.pack(fill="both", expand=True)

        self.build_camera_controls(sidebar)
        self.build_cube_controls(sidebar)
        self.build_file_controls(sidebar)
        self.build_bounds_controls(sidebar)
        self.build_marker_controls(sidebar)
        self.bind_sidebar_scroll(sidebar_shell)

    def build_camera_controls(self, sidebar):
        section = self.section(sidebar, "1. Connect Phone Camera")
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x")
        self.camera_list = ttk.Combobox(row, textvariable=self.app.camera_var, width=16)
        self.camera_list.pack(side="left", fill="x", expand=True)
        self.refresh_button = ttk.Button(row, text="Refresh", command=self.app.refresh_cameras)
        self.refresh_button.pack(side="right", padx=(4, 0))
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(5, 0))
        self.connect_button = ttk.Button(row, text="Connect", command=self.app.toggle_camera)
        self.connect_button.pack(side="left")
        self.freeze_button = ttk.Checkbutton(
            row,
            text="Freeze Frame",
            variable=self.app.frozen,
            command=self.app.toggle_freeze,
        )
        self.freeze_button.pack(side="left", padx=(8, 0))
        self.label(section, variable=self.app.camera_info, small=True).pack(anchor="w", pady=(4, 0))

    def build_cube_controls(self, sidebar):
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
            command=self.app.mark_cube_positions,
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

    def build_file_controls(self, sidebar):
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
        self.save_button = ttk.Button(row, text="Save", command=self.app.save)
        self.save_button.pack(side="left")
        ttk.Button(row, text="Load…", command=self.app.load).pack(side="left", padx=4)
        self.save_as_button = ttk.Button(row, text="Save As…", command=self.app.save_as)
        self.save_as_button.pack(side="left")

    def build_bounds_controls(self, sidebar):
        self.bounds_toggle, self.bounds_body = self.collapsible_section(
            sidebar,
            "Mat Bounds (toio)",
            self.app.toggle_bounds_section,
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
            ttk.Entry(fields, textvariable=self.app.bounds[index], width=8).grid(
                row=r,
                column=c + 1,
                sticky="w",
                padx=(0, 10),
                pady=1,
            )
            self.app.bounds[index].trace_add("write", self.app.bounds_changed)
        row = tk.Frame(self.bounds_body, bg=PANEL)
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(
            row,
            text="Reset 45–455",
            command=lambda: self.app.set_bounds(DEFAULT_BOUNDS, edited=True),
        ).pack(side="left")
        self.bounds_error = self.label(row, small=True)
        self.bounds_error.configure(anchor="w", padx=0, pady=0)

    def build_marker_controls(self, sidebar):
        self.optional_toggle, self.optional_body = self.collapsible_section(
            sidebar,
            "Optional: Manual Box & ArUco",
            self.app.toggle_optional_section,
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
            command=self.app.place_or_reset_box,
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
            variable=self.app.aruco_enabled,
            command=self.app.toggle_aruco,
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
        self.fit_button = ttk.Button(row, text="Fit Box to Markers", command=self.app.fit_box)
        self.fit_button.pack(side="right")

    def bind_sidebar_scroll(self, sidebar_shell):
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
                label.bind("<Button-1>", lambda _event, i=index: self.app.select_corner(i))
            labels.append(label)
        return labels
