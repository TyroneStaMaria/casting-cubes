from pathlib import Path
from time import monotonic_ns

import cv2
import mediapipe as mp
import numpy as np

INDEX_FINGER_TIP = 8
MODEL_PATH = Path(__file__).resolve().parents[1] / "hand_landmarker.task"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")


def open_landmarker():
    if not MODEL_PATH.is_file():
        raise SystemExit("Download the MediaPipe hand model from the project root.\n"
                         f"curl -fL {MODEL_URL} -o gesture_detection/{MODEL_PATH.name}")
    options = mp.tasks.vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_hands=1,
    )
    return mp.tasks.vision.HandLandmarker.create_from_options(options)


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
