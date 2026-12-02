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
from .reference_marks import capture_marks
from .preview import LABELS, Preview

WINDOW = "#e8e0d3"
PANEL = "#faf6ee"
BORDER = "#b8ab95"
TEXT = "#2c2418"
MUTED = "#6e604b"
EDIT_HELP = "Drag each handle to its mat corner. Drag inside the box to move it."
REVIEW_HELP = "Check the mat edges. Click a point to pin its toio coordinates."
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
        root.geometry("1160x760")
        root.minsize(980, 660)
        root.configure(bg=WINDOW)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.detector = cv2.aruco.ArucoDetector(marker_dictionary())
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
        self.current = None
        self.path = Path(__file__).resolve().with_name("calibration.json")
        self.scan_results = queue.Queue()

        self.camera_var = tk.StringVar(root, value="0")
        self.camera_info = tk.StringVar(root, value="Enter a camera index or click Refresh.")
        self.frozen = tk.BooleanVar(root)
        self.status = tk.StringVar(root, value="Select a camera and click Connect.")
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
        tk.Label(status, textvariable=self.status, bg="#f5f1e8", fg=TEXT,
                 font=("Helvetica", 11)).pack(side="left", padx=10, pady=5)
        tk.Label(status, textvariable=self.probe, bg="#f5f1e8", fg=MUTED,
                 font=("Menlo", 10)).pack(side="right", padx=10, pady=5)

        sidebar = tk.Frame(outer, bg=PANEL, width=300,
                           highlightbackground=BORDER, highlightthickness=1)
        sidebar.pack(side="right", fill="y", padx=(12, 0))
        sidebar.pack_propagate(False)
        main = tk.Frame(outer, bg=WINDOW)
        main.pack(side="left", fill="both", expand=True)
        modes = tk.Frame(main, bg=WINDOW)
        modes.pack(fill="x", pady=(0, 7))
        self.edit_button = ttk.Button(modes, text="1. Edit Mat Box (Original)",
                                      command=lambda: self.set_review(False))
        self.edit_button.pack(side="left", padx=(0, 4))
        self.review_button = ttk.Button(modes, text="2. Review Warp (Homography)",
                                        command=lambda: self.set_review(True))
        self.review_button.pack(side="left")
        self.mark_button = ttk.Button(modes, text="Mark cube positions…", command=self.mark_cube_positions)
        self.mark_button.pack(side="left", padx=4)
        self.mode_help = tk.Label(modes, bg=WINDOW, fg=MUTED, font=("Helvetica", 10))
        self.mode_help.pack(side="right", padx=2)
        self.preview = Preview(main, self.edit_corners, self.select_corner, self.show_probe)
        self.preview.pack(fill="both", expand=True)

        section = self.section(sidebar, "1. Camera")
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x")
        self.camera_list = ttk.Combobox(row, textvariable=self.camera_var, width=16)
        self.camera_list.pack(side="left", fill="x", expand=True)
        self.refresh_button = ttk.Button(row, text="Refresh", command=self.refresh_cameras)
        self.refresh_button.pack(side="right", padx=(4, 0))
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(4, 0))
        self.connect_button = ttk.Button(row, text="Connect", command=self.toggle_camera)
        self.connect_button.pack(side="left")
        self.freeze_button = ttk.Checkbutton(row, text="Freeze Frame", variable=self.frozen,
                                              command=self.toggle_freeze)
        self.freeze_button.pack(side="left", padx=(8, 0))
        self.label(section, variable=self.camera_info, small=True).pack(anchor="w", pady=(3, 0))

        section = self.section(sidebar, "2. ArUco Markers (Outside Mat)")
        self.label(section, "DICT_4X4_50 · Put one marker outside each corner.",
                   small=True).pack(anchor="w")
        self.marker_labels = self.corner_grid(section)
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(3, 0))
        self.marker_info = self.label(row, small=True)
        self.marker_info.pack(side="left")
        self.fit_button = ttk.Button(row, text="Fit Box to Markers", command=self.fit_box)
        self.fit_button.pack(side="right")

        section = self.section(sidebar, "3. Mat Box (Original Image)")
        self.corner_labels = self.corner_grid(section, interactive=True)
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(3, 0))
        self.label(row, "Arrow keys move the corner 1 px.\nHold Shift to move it 10 px.",
                   small=True).pack(side="left")
        self.reset_box_button = ttk.Button(row, text="Reset Box", command=self.reset_box)
        self.reset_box_button.pack(side="right")

        section = self.section(sidebar, "4. Mat Coordinates (toio)")
        fields = tk.Frame(section, bg=PANEL)
        fields.pack(fill="x")
        for name, index in (("X min", 0), ("X max", 2), ("Y min", 1), ("Y max", 3)):
            row, column = index % 2, (index // 2) * 2
            self.label(fields, name).grid(row=row, column=column, sticky="w", padx=(0, 6))
            ttk.Entry(fields, textvariable=self.bounds[index], width=8).grid(
                row=row, column=column + 1, sticky="w", padx=(0, 10), pady=1)
            self.bounds[index].trace_add("write", self.bounds_changed)
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(3, 0))
        self.bounds_error = self.label(row, small=True)
        self.bounds_error.configure(anchor="w", padx=0, pady=0)
        ttk.Button(row, text="Reset 45–455",
                   command=lambda: self.set_bounds(DEFAULT_BOUNDS, edited=True)).pack(side="left")

        section = self.section(sidebar, "5. Calibration File")
        self.file_label = tk.Label(section, bg=PANEL, fg=MUTED, font=("Menlo", 10))
        self.file_label.pack(anchor="w")
        row = tk.Frame(section, bg=PANEL)
        row.pack(fill="x", pady=(3, 0))
        self.save_button = ttk.Button(row, text="Save", command=self.save)
        self.save_button.pack(side="left")
        ttk.Button(row, text="Load…", command=self.load).pack(side="left", padx=3)
        self.save_as_button = ttk.Button(row, text="Save As…", command=self.save_as)
        self.save_as_button.pack(side="left")

    @staticmethod
    def label(parent, text="", *, variable=None, small=False):
        return tk.Label(parent, text=text, textvariable=variable, justify="left",
                        bg=PANEL, fg=MUTED if small else TEXT,
                        font=("Helvetica", 10 if small else 11))

    @staticmethod
    def section(sidebar, title):
        section = tk.Frame(sidebar, bg=PANEL, padx=12, pady=3)
        section.pack(fill="x")
        tk.Label(section, text=title, bg=PANEL, fg=TEXT,
                 font=("Helvetica", 11, "bold")).pack(anchor="w", pady=(0, 3))
        tk.Frame(sidebar, height=1, bg="#dfd6c7").pack(fill="x")
        return section

    def corner_grid(self, section, *, interactive=False):
        grid = tk.Frame(section, bg=PANEL)
        grid.pack(fill="x", pady=(3, 0))
        labels = []
        for index, (row, col) in enumerate(((0, 0), (0, 1), (1, 1), (1, 0))):
            label = tk.Label(grid, anchor="w", padx=6, pady=1, bg=PANEL, fg=TEXT,
                             font=("Menlo", 10), highlightthickness=1)
            label.grid(row=row, column=col, sticky="ew", padx=(0, 4), pady=(0, 2))
            grid.columnconfigure(col, weight=1, uniform="corners")
            if interactive:
                label.bind("<Button-1>", lambda _event, i=index: self.select_corner(i))
            labels.append(label)
        return labels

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
            corners[self.selected] = np.clip(corners[self.selected] + delta, 0,
                                             np.array(self.frame_size()) - 1)
            self.edit_corners(corners)
            return "break"

    def frame_size(self):
        height, width = self.frame.shape[:2]
        return width, height

    def refresh_cameras(self):
        self.refresh_button.state(["disabled"])
        self.connect_button.state(["disabled"])
        self.status.set("Looking for cameras at indices 0–5.")
        threading.Thread(target=probe_cameras, args=(self.scan_results, self.capture_index),
                         daemon=True).start()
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
        self.status.set("Select a camera and click Connect." if indices else
                        "No camera found at indices 0–5. You can enter another index.")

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
            self.status.set(f"Could not open camera {index}. Check camera permissions or try another index.")
            return
        self.capture = capture
        self.capture_index = index
        self.camera_var.set(f"{index} — Camera {index}")
        self.status.set(EDIT_HELP if not self.reviewing else REVIEW_HELP)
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
        self.frame = frame
        self.frame_camera = index
        self.markers = detect_markers(self.detector, frame)
        self.apply_frame_size()
        self.update_controls()
        self.render()

    def apply_frame_size(self):
        size = self.frame_size()
        if self.corners is None or self.corner_camera != self.frame_camera:
            self.measured_xy = None
            self.corners = initial_corners(self.markers, size)
            self.reviewing = False
            self.dirty = True
            self.status.set(EDIT_HELP)
        elif self.corner_size != size:
            previous = self.corner_size
            self.corners *= (np.array(size) - 1) / (np.array(previous) - 1)
            self.reviewing = False
            self.dirty = True
            self.status.set(f"Box resized from {previous[0]}×{previous[1]} to {size[0]}×{size[1]}. Check it before you save.")
        self.corner_size = size
        self.corner_camera = self.frame_camera

    def set_review(self, reviewing):
        if reviewing and self.current is None:
            return
        self.reviewing = reviewing
        self.status.set(REVIEW_HELP if reviewing else EDIT_HELP)
        self.probe.set("")
        self.update_controls()
        self.render()

    def render(self):
        if self.reviewing and self.current is not None:
            self.preview.show(self.current.rectified_preview(self.frame), calibration=self.current)
        else:
            self.preview.show(self.frame, markers=self.markers,
                              corners=self.corners if self.frame is not None else None)

    def edit_corners(self, corners):
        if np.array_equal(self.corners, corners):
            return
        self.corners = corners
        self.preview.corners = corners
        self.dirty = True
        self.update_controls()
        self.preview.draw_overlay()

    def mark_cube_positions(self):
        if self.capture is None or self.frame is None:
            return
        if self.frozen.get():
            self.frozen.set(False)
            self.toggle_freeze()
        result = capture_marks(self)
        if result is not None:
            self.measured_xy = result.measured_xy
            self.corners = np.asarray(result.corners, dtype=float)
            self.dirty = True
            self.set_review(True)
            self.status.set("Four marks applied. Check another cube position, then save.")

    def fit_box(self):
        if self.frame is not None and len(self.markers) == 4:
            self.measured_xy = None
            self.dirty = True
            self.set_review(False)
            self.edit_corners(initial_corners(self.markers, self.frame_size()))
            self.status.set("Check the box against the mat. Drag each handle to its mat corner.")

    def reset_box(self):
        if self.frame is not None:
            self.measured_xy = None
            self.dirty = True
            self.set_review(False)
            self.edit_corners(initial_corners({}, self.frame_size()))

    def select_corner(self, index):
        if self.frame is None:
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
            inside = cv2.pointPolygonTest(self.corners.astype(np.float32), (float(x), float(y)), False)
            if inside >= 0:
                mx, my = self.current.map_points([payload])[0]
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
        self.dirty = True
        self.update_controls()
        self.render()

    def validate(self):
        self.current = None
        try:
            x_min, y_min, x_max, y_max = bounds = tuple(float(value.get()) for value in self.bounds)
        except ValueError:
            return "Enter numbers."
        spans = (x_max - x_min, y_max - y_min)
        if not np.isfinite((*bounds, *spans)).all() or min(spans) <= 0:
            return "Max must exceed min."
        if self.frame is not None:
            try:
                self.current = Calibration(
                    self.frame_camera, self.frame_size(),
                    tuple(tuple(map(float, point)) for point in self.corners), bounds, self.measured_xy,
                )
            except ValueError:
                pass
        return ""

    def update_controls(self):
        error = self.validate()
        if error:
            self.bounds_error.configure(text=error, fg="#b91c1c")
            self.bounds_error.pack(side="left", padx=(4, 0))
        else:
            self.bounds_error.pack_forget()
        if self.current is None and self.reviewing:
            self.reviewing = False
            self.status.set(EDIT_HELP)
        self.mode_help.configure(text="Warped image" if self.reviewing else "Original image")
        self.edit_button.state(["!disabled" if self.reviewing else "disabled"])
        self.review_button.state(["!disabled" if self.current and not self.reviewing else "disabled"])
        for button in (self.save_button, self.save_as_button):
            button.state(["!disabled" if self.current else "disabled"])
        self.fit_button.state(["!disabled" if len(self.markers) == 4 else "disabled"])
        self.reset_box_button.state(["!disabled" if self.frame is not None else "disabled"])
        connected = self.capture is not None
        self.mark_button.state(["!disabled" if connected and self.frame is not None and not error else "disabled"])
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
        count = len(self.markers)
        marker_status = f"{count}/4 markers detected" if self.frame is not None else "No camera frame"
        self.marker_info.configure(text=marker_status, fg="#1b5e36" if count == 4 else MUTED)
        for index, (marker_label, corner_label) in enumerate(zip(self.marker_labels, self.corner_labels)):
            found = index in self.markers
            fg, bg, border = ("#1b5e36", "#e3f3e8", "#9fd0b0") if found else ("#8a3b32", "#f7e9e7", "#dfb6b1")
            marker_label.configure(text=f"{'●' if found else '○'} ID {index} · {LABELS[index]}",
                                   fg=fg, bg=bg, highlightbackground=border)
            point = "—" if self.corners is None else ", ".join(f"{value:.0f}" for value in self.corners[index])
            corner_label.configure(text=f"{LABELS[index]}: {point}", highlightbackground="#dfd6c7",
                                   bg="#efe4d2" if self.selected == index else PANEL)
        name = self.path.name
        if len(name) > 31:
            name = name[:19] + "…" + name[-11:]
        self.file_label.configure(text=name + ("*" if self.dirty else ""))

    def save_as(self):
        if self.current is None:
            return False
        path = filedialog.asksaveasfilename(
            parent=self.root, initialdir=self.path.parent, initialfile=self.path.name,
            filetypes=JSON_FILES, defaultextension=".json",
        )
        return bool(path) and self.save(Path(path))

    def save(self, path=None):
        if self.current is None:
            self.status.set("Connect a camera and complete the mat box and coordinate bounds before saving.")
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
        count = len(self.markers)
        suffix = f" · {count}/4 markers visible" if count != 4 else ""
        self.status.set(f"Saved {path.name}{suffix}")
        return True

    def load(self):
        path = filedialog.askopenfilename(parent=self.root, initialdir=self.path.parent, filetypes=JSON_FILES)
        if not path:
            return
        if self.dirty and not messagebox.askyesno("Load Calibration", "Discard unsaved calibration changes?",
                                                 parent=self.root):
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
        self.dirty = False
        self.reviewing = False
        self.status.set(f"Loaded {self.path.name}. Check the mat box.")
        if self.capture is not None and self.capture_index != self.corner_camera:
            self.stop_camera()
        if self.frame is not None:
            if self.frame_camera == self.corner_camera:
                self.apply_frame_size()
            else:
                self.frame = None
                self.frame_camera = None
                self.markers = {}
                self.status.set(f"Loaded {self.path.name}. Click Connect to check the mat box.")
        self.update_controls()
        self.render()

    def close(self):
        if self.dirty:
            decision = messagebox.askyesnocancel("Close Calibration",
                                                 "Save your changes before you close?",
                                                 parent=self.root)
            if decision is None or (decision and not self.save()):
                return
        self.stop_camera()
        self.root.destroy()


def main():
    root = tk.Tk()
    CalibrationApp(root)
    root.mainloop()
