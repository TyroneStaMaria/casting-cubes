"""Show the fingertip position in mat coordinates."""

import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np

from ..vision.hand_tracking import find_hand, fingertip
from .preview import Preview

WAITING_FOR_HAND = "Show one hand to the camera."


class CursorView:
    def __init__(self, root, capture, calibration, landmarker):
        self.root = root
        self.capture = capture
        self.calibration = calibration
        self.landmarker = landmarker
        self.read_failures = 0

        root.title("toio Fingertip Cursor")
        root.geometry("960x620")
        self.status = tk.StringVar(root, value="Waiting for the camera.")
        ttk.Label(root, textvariable=self.status, font=("Menlo", 13)).pack(side="bottom", pady=8)
        self.preview = Preview(root, None, None, lambda _value: None)
        self.preview.pack(fill="both", expand=True)
        root.after_idle(self.poll)

    def poll(self):
        try:
            ok, frame = self.capture.read()
        except cv2.error:
            ok, frame = False, None
        if not ok or frame is None or min(frame.shape[:2]) < 2:
            self.camera_frame_lost()
            self.read_failures += 1
            if self.read_failures >= 3:
                self.capture.release()
                self.status.set("Camera feed lost. Close this window and start the app again.")
                return
            self.status.set("Waiting for the camera.")
        else:
            self.read_failures = 0
            self.show_frame(frame)
        self.root.after(15, self.poll)

    def camera_frame_lost(self):
        self.preview.show(self.preview.frame)

    def show_frame(self, frame):
        tip = fingertip(find_hand(self.landmarker, frame))
        if tip is None:
            self.preview.show(frame)
            self.status.set(WAITING_FOR_HAND)
            return

        # Map the same relative point in the live frame and in the saved frame.
        live_pixel = tip * (np.array(frame.shape[1::-1]) - 1)
        saved_pixel = tip * (np.array(self.calibration.frame_size) - 1)
        x, y = self.calibration.map_points([saved_pixel])[0]
        self.preview.show(frame, fingertip=live_pixel)
        self.status.set(f"toio X {x:.1f}    Y {y:.1f}")
