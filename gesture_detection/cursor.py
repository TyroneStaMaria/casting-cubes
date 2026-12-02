"""Track an index fingertip in the calibrated camera view."""

import tkinter as tk
from pathlib import Path
from time import monotonic_ns
from tkinter import ttk

import cv2
import mediapipe as mp
import numpy as np

from .app import open_camera
from .calibration import Calibration
from .preview import Preview

WAITING_FOR_HAND = "Show one hand to the camera."
INDEX_FINGER_TIP = 8
MODEL_PATH = Path(__file__).with_name("hand_landmarker.task")
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")


def find_hand(landmarker, frame):
    """Return landmarks for one tracked hand."""
    timestamp_ms = monotonic_ns() // 1_000_000
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    hands = landmarker.detect_for_video(image, timestamp_ms).hand_landmarks
    return hands[0] if hands else None


def fingertip(hand):
    if hand is None:
        return None
    tip = hand[INDEX_FINGER_TIP]
    if 0 <= tip.x <= 1 and 0 <= tip.y <= 1:
        return np.array([tip.x, tip.y])
    return None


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


def run_cursor(*, select_and_move=False):
    path = Path(__file__).with_name("calibration.json")
    try:
        calibration = Calibration.load(path)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Could not load {path.name}. {error}") from error

    if not MODEL_PATH.is_file():
        raise SystemExit("Download the MediaPipe hand model from the project root.\n"
                         f"curl -fL {MODEL_URL} -o gesture_detection/{MODEL_PATH.name}")
    options = mp.tasks.vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_hands=1,
    )
    with mp.tasks.vision.HandLandmarker.create_from_options(options) as landmarker:
        run_preview(calibration, landmarker, select_and_move)


def run_preview(calibration, landmarker, select_and_move):
    index = calibration.camera_index
    try:
        capture = open_camera(index)
    except cv2.error as error:
        raise SystemExit(f"Could not open the saved camera at index {index}. {error}") from error
    try:
        if not capture.isOpened():
            raise SystemExit(f"Could not open the saved camera at index {index}. "
                             "Make the phone camera available and try again.")
        root = tk.Tk()
        if select_and_move:
            from .select_and_move import GroupView
            from toio_python import ToioProcessingApp

            app = ToioProcessingApp()
            try:
                app.start()
            except OSError as error:
                raise SystemExit(f"Cannot listen for cubes on port {app.listen_port}. "
                                 "Close the cube display and try again.") from error
            try:
                view = GroupView(root, capture, calibration, landmarker, app)
                try:
                    root.mainloop()
                finally:
                    view.gesture.clear()
            finally:
                app.stop()
        else:
            CursorView(root, capture, calibration, landmarker)
            root.mainloop()
    finally:
        capture.release()
