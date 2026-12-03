import sys

import cv2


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
