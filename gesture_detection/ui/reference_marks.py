"""Collect four visible mat crossings and their measured toio cube coordinates."""

import tkinter as tk
from tkinter import ttk

import numpy as np

from ..vision.calibration import CORNER_LABELS, Calibration
from .preview import AMBER, CYAN, LABELS, Preview

WINDOW = "#e8e0d3"
PANEL = "#faf6ee"
BORDER = "#b8ab95"
TEXT = "#2c2418"
MUTED = "#6e604b"
ERROR = "#b91c1c"
ACTIVE_BG = "#efe4d2"
DONE_FG = "#1b5e36"
DONE_BG = "#e3f3e8"
DONE_BORDER = "#9fd0b0"


def capture_marks(app):
    if app.frame is None:
        return None
    window = tk.Toplevel(app.root)
    window.title("Mark cube positions")
    window.geometry("900x680")
    window.minsize(760, 560)
    window.configure(bg=WINDOW)
    window.transient(app.root)

    started_connected = app.capture is not None
    camera = app.frame_camera
    size = app.frame_size()
    bounds = tuple(float(field.get()) for field in app.bounds)
    points = []
    measured = []
    pending = None
    result = None
    refresh_job = None

    step = tk.StringVar(window)
    instruction = tk.StringVar(window)
    status = tk.StringVar(window)

    header = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
    header.pack(fill="x", padx=10, pady=(10, 6))
    tk.Label(
        header,
        textvariable=step,
        bg=PANEL,
        fg=TEXT,
        font=("Helvetica", 15, "bold"),
    ).pack(anchor="w", padx=12, pady=(8, 2))
    tk.Label(
        header,
        textvariable=instruction,
        bg=PANEL,
        fg=MUTED,
        justify="left",
        font=("Helvetica", 11),
    ).pack(anchor="w", padx=12, pady=(0, 6))

    pill_row = tk.Frame(header, bg=PANEL)
    pill_row.pack(fill="x", padx=12, pady=(0, 8))
    pills = []
    for index in range(4):
        pill = tk.Label(
            pill_row,
            anchor="w",
            padx=8,
            pady=3,
            font=("Menlo", 10),
            highlightthickness=1,
        )
        pill.pack(side="left", fill="x", expand=True, padx=(0 if index == 0 else 6, 0))
        pills.append(pill)

    footer = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
    footer.pack(side="bottom", fill="x", padx=10, pady=(6, 10))
    status_label = tk.Label(
        footer,
        textvariable=status,
        bg=PANEL,
        fg=TEXT,
        font=("Helvetica", 11),
    )
    status_label.pack(anchor="w", padx=12, pady=(8, 4))

    row = tk.Frame(footer, bg=PANEL)
    row.pack(fill="x", padx=12, pady=(0, 10))

    view = Preview(window, None, None, lambda _: None)
    view.pack(fill="both", expand=True, padx=10, pady=0)

    fields = []
    for axis in ("toio X", "toio Y"):
        tk.Label(row, text=axis, bg=PANEL, fg=TEXT, font=("Helvetica", 11)).pack(side="left")
        field = ttk.Entry(row, width=8)
        field.pack(side="left", padx=(4, 12))
        fields.append(field)

    def close_window():
        nonlocal refresh_job
        if refresh_job is not None:
            window.after_cancel(refresh_job)
            refresh_job = None
        if window.winfo_exists():
            window.destroy()

    def set_status(message, *, error=False):
        status.set(message)
        status_label.configure(fg=ERROR if error else TEXT)

    def update_pills():
        active = len(points)
        for index, pill in enumerate(pills):
            code = LABELS[index]
            if index < active:
                mx, my = measured[index]
                pill.configure(
                    text=f"✓ {index + 1} {code}: {mx:g}, {my:g}",
                    fg=DONE_FG,
                    bg=DONE_BG,
                    highlightbackground=DONE_BORDER,
                )
            elif index == active:
                marker = "●" if pending is not None else "○"
                pill.configure(
                    text=f"{marker} {index + 1} {code}: current",
                    fg=TEXT,
                    bg=ACTIVE_BG,
                    highlightbackground=BORDER,
                )
            else:
                pill.configure(
                    text=f"○ {index + 1} {code}: —",
                    fg=MUTED,
                    bg=PANEL,
                    highlightbackground="#dfd6c7",
                )

    def draw_marks():
        if view.frame is None:
            return
        if len(points) >= 2:
            coords = [view.display_points(point) for point in points]
            for start, end in zip(coords, coords[1:]):
                view.create_line(*start, *end, fill=CYAN, dash=(5, 4), width=2, tags="overlay")
        for index, point in enumerate(points):
            x, y = view.display_points(point)
            view.crosshair(x, y, CYAN, 9)
            view.tag(x + 14, y - 10, f"{index + 1} {LABELS[index]}", color=CYAN)
        if pending is not None:
            index = len(points)
            x, y = view.display_points(pending)
            if points:
                prev_x, prev_y = view.display_points(points[-1])
                view.create_line(prev_x, prev_y, x, y, fill=AMBER, dash=(4, 4), width=1.5, tags="overlay")
            view.create_oval(x - 10, y - 10, x + 10, y + 10, outline=AMBER, width=2, tags="overlay")
            view.crosshair(x, y, AMBER, 10)
            view.tag(x + 14, y - 10, f"{index + 1} {LABELS[index]}?", color=AMBER)

    def refresh_step():
        index = len(points)
        corner = CORNER_LABELS[index]
        step.set(f"Mark {index + 1} of 4 · {corner}")
        instruction.set(
            f"1. Center a toio cube on a visible mat crossing near {corner.lower()} and read its X and Y.\n"
            "2. Lift the cube, click that crossing in the image, enter X and Y below, then click Keep mark."
        )
        advance.configure(text="Apply marks" if index == 3 else "Keep mark")
        back.state(["!disabled" if points else "disabled"])
        if pending is None:
            set_status("Click the crossing in the camera image to place this mark.")
        else:
            set_status("Enter the cube X and Y from the toio readout. Click the image again to adjust.")
        update_pills()

    def click(event):
        nonlocal pending
        if view.frame is not None and view.normalized_point(event) is not None:
            pending = tuple(view.frame_point(event))
            set_status("Enter the cube X and Y from the toio readout. Click again to adjust.")
            update_pills()
            view.show(app.frame)
            draw_marks()
            fields[0].focus_set()

    def undo():
        nonlocal pending
        if not points:
            return
        pending = points.pop()
        values = measured.pop()
        for field, value in zip(fields, values):
            field.delete(0, "end")
            field.insert(0, f"{value:g}")
        refresh_step()
        view.show(app.frame)
        draw_marks()

    def keep():
        nonlocal pending, result
        if pending is None:
            set_status("Click a crossing in the camera image first.", error=True)
            return
        try:
            xy = tuple(float(field.get().strip()) for field in fields)
            if not np.isfinite(xy).all():
                raise ValueError
        except ValueError:
            set_status("Enter a number for both toio X and Y.", error=True)
            return
        if len(points) == 3:
            try:
                result = Calibration(
                    camera,
                    size,
                    tuple([*points, pending]),
                    bounds,
                    tuple([*measured, xy]),
                )
            except ValueError as error:
                set_status(str(error), error=True)
                return
            close_window()
            return
        points.append(pending)
        measured.append(xy)
        pending = None
        for field in fields:
            field.delete(0, "end")
        refresh_step()
        view.show(app.frame)
        draw_marks()

    def on_x_return(_event):
        if not fields[1].get().strip():
            fields[1].focus_set()
        else:
            keep()
        return "break"

    def on_y_return(_event):
        keep()
        return "break"

    fields[0].bind("<Return>", on_x_return)
    fields[1].bind("<Return>", on_y_return)

    back = ttk.Button(row, text="Back", command=undo)
    back.pack(side="left")
    advance = ttk.Button(row, text="Keep mark", command=keep)
    advance.pack(side="left", padx=6)
    ttk.Button(row, text="Cancel", command=close_window).pack(side="right")

    view.bind("<Button-1>", click)
    window.protocol("WM_DELETE_WINDOW", close_window)
    refresh_step()

    def refresh_frame():
        nonlocal refresh_job
        refresh_job = None
        if not window.winfo_exists():
            return
        if (
            (started_connected and app.capture is None)
            or app.frame is None
            or app.frame_camera != camera
            or app.frame_size() != size
        ):
            app.status.set("Camera changed. Reconnect and mark the cube positions again.")
            close_window()
            return
        view.show(app.frame)
        draw_marks()
        refresh_job = window.after(80, refresh_frame)

    window.grab_set()
    refresh_job = window.after_idle(refresh_frame)
    app.root.wait_window(window)
    return result
