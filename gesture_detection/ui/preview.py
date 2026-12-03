"""Draw the original camera image, calibration overlays, and the warped mat."""

import tkinter as tk

import cv2
import numpy as np
from PIL import Image, ImageTk

from ..vision.calibration import clockwise_convex

BACKGROUND = "#181614"
AMBER = "#f59e0b"
CYAN = "#22d3ee"
LABELS = ("TL", "TR", "BR", "BL")


class Preview(tk.Canvas):
    def __init__(
        self,
        parent,
        on_edit,
        on_select,
        on_probe,
        *,
        empty_title="No camera connected",
        empty_hint="Select a camera and click Connect.",
    ):
        super().__init__(parent, background=BACKGROUND, highlightthickness=0)
        self.on_edit = on_edit
        self.on_select = on_select
        self.on_probe = on_probe
        self.empty_title = empty_title
        self.empty_hint = empty_hint
        self.frame = None
        self.markers = {}
        self.corners = None
        self.measured_xy = None
        self.calibration = None
        self.fingertip = None
        self.hint = None
        self.selected = None
        self.image = None
        self.zoom_image = None
        self.image_item = self.create_image(0, 0, anchor="nw")
        self.offset = np.zeros(2)
        self.scale = np.ones(2)
        self.drag = None
        self.hover = None
        self.pin = None

        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.move_drag)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Motion>", self.move_pointer)
        self.bind("<Leave>", self.leave)
        self.bind("<Button-3>", self.clear_probe)
        self.bind("<Button-2>", self.clear_probe)

    def show(
        self,
        frame,
        *,
        markers=None,
        corners=None,
        calibration=None,
        fingertip=None,
        measured_xy=None,
        hint=None,
    ):
        if (self.calibration is None) != (calibration is None) or frame is None:
            self.drag = self.pin = self.hover = None
            self.on_probe("")
        self.frame = frame
        self.markers = markers or {}
        self.corners = corners
        self.measured_xy = measured_xy
        self.calibration = calibration
        self.fingertip = fingertip
        self.hint = hint
        self.draw()

    def draw(self):
        self.delete("overlay")
        width, height = self.winfo_width(), self.winfo_height()
        if self.frame is None:
            self.itemconfigure(self.image_item, state="hidden")
            self.create_text(
                width / 2,
                height / 2 - 18,
                text=self.empty_title,
                fill="#faf6ee",
                font=("Helvetica", 16, "bold"),
                justify="center",
                tags="overlay",
            )
            self.create_text(
                width / 2,
                height / 2 + 18,
                text=self.empty_hint,
                fill="#d7cbbb",
                font=("Helvetica", 12),
                justify="center",
                tags="overlay",
            )
            return

        frame_height, frame_width = self.frame.shape[:2]
        fit = min(width / frame_width, height / frame_height)
        display_width = max(2, round(frame_width * fit))
        display_height = max(2, round(frame_height * fit))
        self.offset = np.array([(width - display_width) / 2, (height - display_height) / 2])
        self.scale = np.array([
            (display_width - 1) / (frame_width - 1),
            (display_height - 1) / (frame_height - 1),
        ])
        resized = cv2.resize(self.frame, (display_width, display_height))
        self.image = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)))
        self.coords(self.image_item, *self.offset)
        self.itemconfigure(self.image_item, image=self.image, state="normal")
        self.draw_overlay()

    def display_points(self, points):
        return np.asarray(points) * self.scale + self.offset

    def tag(self, x, y, text, *, anchor="center", color="#faf6ee"):
        label = self.create_text(
            x,
            y,
            text=text,
            fill=color,
            anchor=anchor,
            font=("Helvetica", 10, "bold"),
            tags="overlay",
        )
        left, top, right, bottom = self.bbox(label)
        background = self.create_rectangle(
            left - 4,
            top - 2,
            right + 4,
            bottom + 2,
            fill=BACKGROUND,
            outline="",
            tags="overlay",
        )
        self.tag_lower(background, label)

    def draw_overlay(self):
        self.delete("overlay")
        if self.frame is None:
            return
        if self.fingertip is not None:
            x, y = self.display_points(self.fingertip)
            self.crosshair(x, y, CYAN, 12)
        if self.calibration is not None:
            self.draw_review()
            return

        for marker_id, marker in self.markers.items():
            points = self.display_points(marker)
            self.create_polygon(*points.ravel(), fill="", outline=CYAN, width=2, tags="overlay")
            self.tag(*points.mean(axis=0), f"{marker_id} {LABELS[marker_id]}", color=CYAN)

        if self.corners is None:
            if self.hint:
                self.tag(self.winfo_width() / 2, 20, self.hint, color="#faf6ee")
            return

        points = self.display_points(self.corners)
        valid = clockwise_convex(self.corners)
        is_cube_marks = self.measured_xy is not None
        color = (CYAN if is_cube_marks else AMBER) if valid else "#dc2626"
        if valid and not is_cube_marks:
            self.draw_grid(points, (0.5,), color)
        outline_kwargs = {"dash": (6, 4)} if is_cube_marks else {}
        self.create_polygon(*points.ravel(), fill="", outline=color, width=2, tags="overlay", **outline_kwargs)
        center = points.mean(axis=0)
        for index, ((x, y), label) in enumerate(zip(points, LABELS)):
            if self.selected == index:
                self.create_oval(
                    x - 11, y - 11, x + 11, y + 11, outline="#ffffff", width=2, tags="overlay"
                )
            if is_cube_marks:
                self.crosshair(x, y, color, 8)
                self.create_oval(
                    x - 5, y - 5, x + 5, y + 5, fill=color, outline=BACKGROUND, width=1.5, tags="overlay"
                )
            else:
                self.create_oval(
                    x - 7, y - 7, x + 7, y + 7, fill=color, outline=BACKGROUND, width=2, tags="overlay"
                )
            delta = np.array([x, y]) - center
            label_point = np.array([x, y]) + 22 * delta / max(1, np.linalg.norm(delta))
            caption = f"{index + 1} {label}" if is_cube_marks else label
            self.tag(
                *np.clip(label_point, [22, 12], [self.winfo_width() - 22, self.winfo_height() - 12]),
                caption,
                color=color if is_cube_marks else "#faf6ee",
            )
        if not valid:
            self.tag(
                self.winfo_width() / 2,
                18,
                "Keep the four points in clockwise order. Keep the edges apart.",
                color="#fca5a5",
            )
        elif self.hint:
            self.tag(self.winfo_width() / 2, 20, self.hint, color="#faf6ee")
        if self.drag is not None and isinstance(self.drag[0], int):
            self.draw_zoom(self.drag[0])

    def draw_grid(self, points, positions, color):
        tl, tr, br, bl = points
        for ratio in positions:
            for start, end in (
                (tl + ratio * (tr - tl), bl + ratio * (br - bl)),
                (tl + ratio * (bl - tl), tr + ratio * (br - tr)),
            ):
                self.create_line(*start, *end, fill=color, dash=(4, 4), tags="overlay")

    def draw_zoom(self, index):
        x, y = self.display_points(self.corners[index])
        self.crosshair(x, y, "#ffffff", 15)
        patch = cv2.getRectSubPix(self.frame, (37, 37), tuple(self.corners[index]))
        patch = cv2.resize(patch, (112, 112), interpolation=cv2.INTER_NEAREST)
        self.zoom_image = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(patch, cv2.COLOR_BGR2RGB)))
        left = self.winfo_width() - 124 if x < 140 and y < 140 else 12
        self.create_rectangle(left - 1, 11, left + 113, 125, outline="#ffffff", tags="overlay")
        self.create_image(left, 12, image=self.zoom_image, anchor="nw", tags="overlay")
        self.crosshair(left + 56, 68, "#ffffff", 12)

    def draw_review(self):
        height, width = self.frame.shape[:2]
        points = self.display_points([(0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)])
        self.draw_grid(points, (0.25, 0.5, 0.75), "#fff3cf")
        self.create_polygon(*points.ravel(), fill="", outline=AMBER, width=2, tags="overlay")
        x_min, y_min, x_max, y_max = self.calibration.bounds
        values = ((x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max))
        for label, (x, y), (dx, dy), anchor, (mx, my) in zip(
            LABELS,
            points,
            [(7, 7), (-7, 7), (-7, -7), (7, -7)],
            ("nw", "ne", "se", "sw"),
            values,
        ):
            self.tag(x + dx, y + dy, f"{label} ({mx:g}, {my:g})", anchor=anchor)

        if self.calibration.measured_xy is not None:
            span_x, span_y = x_max - x_min, y_max - y_min
            for index, (mx, my) in enumerate(self.calibration.measured_xy):
                nx = (mx - x_min) / span_x
                ny = (my - y_min) / span_y
                if 0 <= nx <= 1 and 0 <= ny <= 1:
                    px, py = self.display_points((nx * (width - 1), ny * (height - 1)))
                    self.create_oval(
                        px - 5, py - 5, px + 5, py + 5, outline=CYAN, width=2, tags="overlay"
                    )
                    self.tag(px + 13, py - 10, f"M{index + 1}", color=CYAN)

        point = self.pin if self.pin is not None else self.hover
        if point is None:
            return
        x, y = self.display_points(point * [width - 1, height - 1])
        self.crosshair(x, y, CYAN, 9)
        mat_x, mat_y = np.array([x_min, y_min]) + point * [x_max - x_min, y_max - y_min]
        self.on_probe(f"Mat ({mat_x:.1f}, {mat_y:.1f})" + (" · Pinned" if self.pin is not None else ""))

    def crosshair(self, x, y, color, radius):
        for line in ((x - radius, y, x + radius, y), (x, y - radius, x, y + radius)):
            self.create_line(*line, fill=BACKGROUND, width=3, tags="overlay")
            self.create_line(*line, fill=color, width=1, tags="overlay")

    def frame_point(self, event):
        return (np.array([event.x, event.y]) - self.offset) / self.scale

    def normalized_point(self, event):
        height, width = self.frame.shape[:2]
        point = self.frame_point(event) / [width - 1, height - 1]
        return point if ((point >= 0) & (point <= 1)).all() else None

    def target(self, event):
        if self.corners is None:
            return None
        points = self.display_points(self.corners)
        distances = np.linalg.norm(points - [event.x, event.y], axis=1)
        nearest = int(np.argmin(distances))
        if distances[nearest] <= 16:
            return nearest
        if (
            self.measured_xy is None
            and cv2.pointPolygonTest(
                self.corners.astype(np.float32), tuple(self.frame_point(event)), False
            )
            >= 0
        ):
            return "box"
        return None

    def move_pointer(self, event):
        if self.frame is None:
            self.configure(cursor="")
            return
        if self.calibration is not None:
            self.hover = self.normalized_point(event)
            self.draw_overlay()
            if self.pin is None and self.hover is None:
                self.on_probe("")
        elif self.corners is not None:
            target = self.target(event)
            cursor = "fleur" if target == "box" else "crosshair" if target is not None else ""
            self.configure(cursor=cursor)
            show_probe = target is not None or (
                self.measured_xy is not None and self.normalized_point(event) is not None
            )
            self.on_probe(self.frame_point(event) if show_probe else "")
        else:
            self.configure(cursor="")

    def press(self, event):
        if self.frame is None:
            return
        if self.calibration is not None:
            self.pin = self.normalized_point(event)
            self.draw_overlay()
        elif self.corners is not None and self.on_edit is not None:
            self.focus_set()
            target = self.target(event)
            if target is not None:
                self.drag = (target, self.frame_point(event), self.corners.copy())
                if isinstance(target, int) and self.on_select is not None:
                    self.on_select(target)

    def move_drag(self, event):
        if self.drag is None or self.on_edit is None:
            return
        target, start, original = self.drag
        frame_height, frame_width = self.frame.shape[:2]
        limit = np.array([frame_width - 1, frame_height - 1])
        delta = self.frame_point(event) - start
        if target == "box":
            corners = original + np.clip(delta, -original.min(axis=0), limit - original.max(axis=0))
        else:
            corners = original.copy()
            corners[target] = np.clip(original[target] + delta, 0, limit)
            self.on_probe(f"Pixel ({corners[target, 0]:.0f}, {corners[target, 1]:.0f})")
        self.on_edit(corners)

    def release(self, _event):
        if self.drag is not None:
            self.drag = None
            self.draw_overlay()

    def clear_probe(self, _event=None):
        if self.calibration is not None:
            self.pin = self.hover = None
            self.on_probe("")
            self.draw_overlay()

    def leave(self, _event):
        self.hover = None
        if self.pin is None:
            self.on_probe("")
            self.draw_overlay()
