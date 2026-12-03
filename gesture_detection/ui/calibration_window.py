"""Run the single-user toio mat calibration window."""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np

from ..vision.calibration import Calibration, DEFAULT_BOUNDS, detect_markers, initial_corners, marker_dictionary
from .calibration_layout import DIVIDER, MUTED, PANEL, TEXT, WINDOW, CalibrationLayout
from ..vision.camera import open_camera, probe_cameras
from .preview import LABELS
from .reference_marks import capture_marks

CONNECT_HELP = "Step 1: Select your phone camera and click Connect."
CALIBRATE_HELP = "Step 2: Click Mark cube positions… to record 4 visible mat crossings."
REVIEW_HELP = "Step 3: Check a cube position in Review Warp (click to pin), then click Save."
CUBE_VIEW_HELP = "Cube marks shown in cyan. Drag a mark to fine-tune, or switch to Review Warp."
MANUAL_BOX_HELP = "Manual box: drag each handle to its mat corner, or drag inside to move it."

JSON_FILES = [("Calibration JSON", "*.json")]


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
        self.path = Path(__file__).resolve().parents[1] / "calibration.json"
        self.scan_results = queue.Queue()

        self.camera_var = tk.StringVar(root, value="0")
        self.camera_info = tk.StringVar(root, value="Enter a camera index or click Refresh.")
        self.frozen = tk.BooleanVar(root)
        self.aruco_enabled = tk.BooleanVar(root, value=False)
        self.status = tk.StringVar(root, value=CONNECT_HELP)
        self.probe = tk.StringVar(root)
        self.bounds = [tk.StringVar(root, value=f"{number:g}") for number in DEFAULT_BOUNDS]

        self.layout = CalibrationLayout(self)
        self.update_controls()
        self.bind_keys()

    def toggle_bounds_section(self):
        self.set_bounds_expanded(not self.bounds_expanded)

    def set_bounds_expanded(self, expanded):
        self.bounds_expanded = expanded
        if expanded:
            self.layout.bounds_body.pack(fill="x")
        else:
            self.layout.bounds_body.pack_forget()
        self.update_collapsible_headers()
        self.root.after_idle(self.layout.sync_sidebar_scroll)

    def toggle_optional_section(self):
        self.set_optional_expanded(not self.optional_expanded)

    def set_optional_expanded(self, expanded):
        self.optional_expanded = expanded
        if expanded:
            self.layout.optional_body.pack(fill="x")
        else:
            self.layout.optional_body.pack_forget()
        self.update_collapsible_headers()
        self.root.after_idle(self.layout.sync_sidebar_scroll)

    def update_collapsible_headers(self):
        bounds_text = self.format_bounds_summary()
        if self.bounds_expanded:
            self.layout.bounds_toggle.configure(text="▾ Mat Bounds (toio)")
        else:
            self.layout.bounds_toggle.configure(text=f"▸ Mat Bounds (toio: {bounds_text})")

        suffixes = []
        if not self.optional_expanded:
            if self.corners is not None and self.measured_xy is None:
                suffixes.append("Box active")
            if self.aruco_enabled.get():
                suffixes.append("ArUco on")
        suffix = f" · {', '.join(suffixes)}" if suffixes else ""
        arrow = "▾" if self.optional_expanded else "▸"
        self.layout.optional_toggle.configure(text=f"{arrow} Optional: Manual Box & ArUco{suffix}")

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
        self.root.after_idle(self.layout.sync_sidebar_scroll)

    def bind_keys(self):
        for key in ("<Command-s>", "<Control-s>"):
            self.root.bind(key, lambda _event: self.save())
        for key in ("<Command-o>", "<Control-o>"):
            self.root.bind(key, lambda _event: self.load())
        self.root.bind("<Escape>", self.layout.preview.clear_probe)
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
        if event.keysym == "Tab" and event.widget is self.layout.preview:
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
        self.layout.refresh_button.state(["disabled"])
        self.layout.connect_button.state(["disabled"])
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
        self.layout.camera_list.configure(values=[f"{i} — Camera {i}" for i in indices])
        self.layout.refresh_button.state(["!disabled"])
        self.layout.connect_button.state(["!disabled"])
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
            self.layout.preview.selected = None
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
            self.layout.preview.show(
                self.current.rectified_preview(self.frame),
                calibration=self.current,
            )
        else:
            hint = None
            if self.frame is not None and self.corners is None:
                hint = "Camera live — click Mark cube positions… to calibrate"
            self.layout.preview.show(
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
        self.layout.preview.corners = corners
        self.dirty = True
        self.update_controls()
        self.layout.preview.draw_overlay()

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
            self.layout.preview.selected = None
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
        self.layout.preview.selected = None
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
        self.layout.preview.selected = None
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
        self.layout.preview.selected = index
        self.layout.preview.focus_set()
        self.update_controls()
        self.layout.preview.draw_overlay()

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
            self.layout.bounds_error.configure(text=error, fg="#b91c1c")
            self.layout.bounds_error.pack(side="left", padx=(6, 0))
            if not self.bounds_expanded:
                self.set_bounds_expanded(True)
        else:
            self.layout.bounds_error.pack_forget()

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
            self.layout.mode_help.configure(text="Not calibrated", fg=MUTED)
        elif is_cube:
            self.layout.mode_help.configure(text=f"Cube calibration · {view_name}", fg="#1b5e36")
        else:
            self.layout.mode_help.configure(text=f"Manual box · {view_name}", fg="#92400e")

        self.layout.edit_button.state(["!disabled" if self.reviewing else "disabled"])
        self.layout.review_button.state(["!disabled" if self.current and not self.reviewing else "disabled"])
        for button in (self.layout.save_button, self.layout.save_as_button):
            button.state(["!disabled" if self.current else "disabled"])

        connected = self.capture is not None
        self.layout.mark_button.state(["!disabled" if self.frame is not None and not error else "disabled"])
        self.layout.connect_button.configure(text="Disconnect" if connected else "Connect")
        self.layout.freeze_button.state(["!disabled" if connected and self.frame is not None else "disabled"])
        self.layout.camera_list.state(["disabled" if connected else "!disabled"])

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
            self.layout.calibration_badge.configure(
                text=badge_text,
                fg="#1b5e36",
                bg="#e3f3e8",
                highlightbackground="#9fd0b0",
            )
            for index, label in enumerate(self.layout.measured_labels):
                mx, my = self.measured_xy[index]
                label.configure(
                    text=f"{LABELS[index]}: {mx:g}, {my:g}",
                    fg=TEXT,
                    bg=PANEL,
                    highlightbackground=DIVIDER,
                )
            if not self.layout.measured_grid_frame.winfo_ismapped():
                self.layout.measured_grid_frame.pack(fill="x", pady=(4, 0))
        elif has_calibration:
            self.layout.calibration_badge.configure(
                text="Manual mat box active (optional fallback)",
                fg="#92400e",
                bg="#fef3c7",
                highlightbackground="#f59e0b",
            )
            if self.layout.measured_grid_frame.winfo_ismapped():
                self.layout.measured_grid_frame.pack_forget()
        else:
            self.layout.calibration_badge.configure(
                text="Not calibrated yet",
                fg=MUTED,
                bg="#f1eadc",
                highlightbackground=DIVIDER,
            )
            if self.layout.measured_grid_frame.winfo_ismapped():
                self.layout.measured_grid_frame.pack_forget()

        # Optional Manual Box controls
        is_manual_box = has_calibration and not is_cube
        self.layout.manual_box_button.configure(text="Reset Box" if is_manual_box else "Place Manual Box")
        self.layout.manual_box_button.state(["!disabled" if self.frame is not None else "disabled"])
        for index, corner_label in enumerate(self.layout.corner_labels):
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
            self.layout.aruco_off_note.pack_forget()
            if not self.layout.aruco_active_frame.winfo_ismapped():
                self.layout.aruco_active_frame.pack(fill="x", pady=(2, 0))
        else:
            self.layout.aruco_active_frame.pack_forget()
            if not self.layout.aruco_off_note.winfo_ismapped():
                self.layout.aruco_off_note.pack(anchor="w")

        self.layout.fit_button.state(
            ["!disabled" if aruco_on and self.frame is not None and len(self.markers) == 4 else "disabled"]
        )
        count = len(self.markers)
        marker_status = f"{count}/4 markers detected" if self.frame is not None else "No camera frame"
        self.layout.marker_info.configure(text=marker_status, fg="#1b5e36" if count == 4 else MUTED)
        for index, marker_label in enumerate(self.layout.marker_labels):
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
        self.layout.file_label.configure(text=name + ("*" if self.dirty else ""))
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
        self.layout.preview.selected = None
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
