import tkinter as tk
from pathlib import Path

import cv2

from ..vision.calibration import Calibration
from ..vision.camera import open_camera
from ..ui.cursor import CursorView
from ..vision.hand_tracking import open_landmarker
from .select_and_move import GroupView


def run_tracking(*, select_and_move=False):
    path = Path(__file__).resolve().parents[1] / "calibration.json"
    try:
        calibration = Calibration.load(path)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Could not load {path.name}. {error}") from error

    with open_landmarker() as landmarker:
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
            from robot.toio_python import ToioProcessingApp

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
