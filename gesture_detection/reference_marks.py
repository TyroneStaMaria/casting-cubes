"""Collect four image points and their measured toio coordinates."""

import tkinter as tk
from tkinter import ttk

import numpy as np

from .calibration import CORNER_LABELS, Calibration
from .preview import CYAN, Preview


def capture_marks(app):
    window = tk.Toplevel(app.root)
    window.title("Mark cube positions")
    window.geometry("840x620")
    window.transient(app.root)
    camera = app.frame_camera
    size = app.frame_size()
    bounds = tuple(float(field.get()) for field in app.bounds)
    points = []
    measured = []
    pending = None
    result = None
    step = tk.StringVar(window)
    status = tk.StringVar(window)
    ttk.Label(window, textvariable=step, font=("Helvetica", 16, "bold")).pack(pady=(8, 2))
    ttk.Label(window, text="Place the cube on a visible grid crossing near this corner. Read its X and Y.").pack()
    ttk.Label(window, text="Lift the cube, click that crossing in the image, and enter the readings below.").pack()
    view = Preview(window, None, None, lambda _: None)
    row = ttk.Frame(window)
    row.pack(side="bottom", pady=6)
    ttk.Label(window, textvariable=status).pack(side="bottom")
    view.pack(fill="both", expand=True, padx=8, pady=6)
    fields = []
    for axis in ("X", "Y"):
        ttk.Label(row, text=axis).pack(side="left")
        field = ttk.Entry(row, width=7)
        field.pack(side="left", padx=(2, 10))
        fields.append(field)

    def refresh_step():
        index = len(points)
        step.set(f"Mark {index + 1} of 4 · {CORNER_LABELS[index]}")
        advance.configure(text="Apply marks" if index == 3 else "Keep mark")
        back.state(["!disabled" if points else "disabled"])
        status.set("Click the crossing to place the digital mark.")

    def click(event):
        nonlocal pending
        if view.frame is not None and view.normalized_point(event) is not None:
            pending = tuple(view.frame_point(event))
            status.set("Enter the X and Y from the toio window. Click again to adjust the mark.")
            fields[0].focus_set()

    def undo():
        nonlocal pending
        pending = points.pop()
        values = measured.pop()
        for field, value in zip(fields, values):
            field.delete(0, "end")
            field.insert(0, f"{value:g}")
        refresh_step()

    def keep():
        nonlocal pending, result
        if pending is None:
            status.set("Click a point in the camera image first.")
            return
        try:
            xy = tuple(float(field.get()) for field in fields)
            if not np.isfinite(xy).all():
                raise ValueError
        except ValueError:
            status.set("Enter a number for both X and Y.")
            return
        if len(points) == 3:
            try:
                result = Calibration(camera, size, tuple([*points, pending]), bounds, tuple([*measured, xy]))
            except ValueError as error:
                status.set(str(error))
                return
            window.destroy()
            return
        points.append(pending)
        measured.append(xy)
        pending = None
        for field in fields:
            field.delete(0, "end")
        refresh_step()

    back = ttk.Button(row, text="Back", command=undo)
    back.pack(side="left")
    advance = ttk.Button(row, command=keep)
    advance.pack(side="left", padx=4)
    ttk.Button(row, text="Cancel", command=window.destroy).pack(side="left")
    view.bind("<Button-1>", click)
    refresh_step()

    def refresh_frame():
        if app.capture is None or app.frame_camera != camera or app.frame_size() != size:
            app.status.set("Camera changed. Reconnect and capture the marks again.")
            window.destroy()
            return
        view.show(app.frame)
        visible = points if pending is None else [*points, pending]
        for index, point in enumerate(visible):
            x, y = view.display_points(point)
            view.crosshair(x, y, CYAN, 9)
            view.tag(x + 10, y - 10, str(index + 1), color=CYAN)
        window.after(80, refresh_frame)

    window.grab_set()
    window.after_idle(refresh_frame)
    app.root.wait_window(window)
    return result
