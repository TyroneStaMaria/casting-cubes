"""Detect reference markers and map camera pixels to toio mat coordinates."""

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

CORNER_LABELS = ("Top left", "Top right", "Bottom right", "Bottom left")
DICTIONARY_NAME = "DICT_4X4_50"
DEFAULT_BOUNDS = (45.0, 45.0, 455.0, 455.0)


def marker_dictionary():
    return cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)


def detect_markers(detector, frame):
    corners, ids, _ = detector.detectMarkers(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    if ids is None:
        return {}

    # A duplicate ID cannot identify a unique reference location.
    marker_ids = ids.ravel().tolist()
    return {
        marker_id: points.reshape(4, 2)
        for marker_id, points in zip(marker_ids, corners)
        if marker_id in range(4) and marker_ids.count(marker_id) == 1
    }


def initial_corners(markers, frame_size):
    """Suggest a box using the inward marker corners or a centered rectangle."""
    if len(markers) == 4:
        center = np.mean([markers[i] for i in range(4)], axis=(0, 1))
        suggested = np.array([
            points[np.argmin(np.linalg.norm(points - center, axis=1))]
            for points in (markers[i] for i in range(4))
        ], dtype=float)
        if clockwise_convex(suggested):
            return suggested

    width, height = (size - 1 for size in frame_size)
    return np.array([
        (width * 0.2, height * 0.2),
        (width * 0.8, height * 0.2),
        (width * 0.8, height * 0.8),
        (width * 0.2, height * 0.8),
    ])


def clockwise_convex(corners):
    edges = np.roll(corners, -1, axis=0) - corners
    next_edges = np.roll(edges, -1, axis=0)
    turns = edges[:, 0] * next_edges[:, 1] - edges[:, 1] * next_edges[:, 0]
    return bool(np.all(turns > 1))


@dataclass(frozen=True)
class Calibration:
    camera_index: int
    frame_size: tuple[int, int]
    corners: tuple[tuple[float, float], ...]
    bounds: tuple[float, float, float, float]

    measured_xy: tuple[tuple[float, float], ...] | None = None

    def __post_init__(self):
        if type(self.camera_index) is not int or self.camera_index < 0:
            raise ValueError("Enter a camera index of 0 or more.")

        if len(self.frame_size) != 2 or any(
            type(size) is not int or size < 2 for size in self.frame_size
        ):
            raise ValueError("The frame must have a valid width and height.")
        width, height = self.frame_size
        corners = np.asarray(self.corners, dtype=float)
        if (
            corners.shape != (4, 2)
            or not np.isfinite(corners).all()
            or (corners < 0).any()
            or (corners > [width - 1, height - 1]).any()
        ):
            raise ValueError("Put all four corners inside the camera frame.")
        if not clockwise_convex(corners):
            raise ValueError("Put the four corners in clockwise order. Keep the edges apart.")

        if self.measured_xy is not None:
            points = np.asarray(self.measured_xy, dtype=float)
            if points.shape != (4, 2) or not np.isfinite(points).all() or not clockwise_convex(points):
                raise ValueError("Enter four distinct cube positions in TL, TR, BR, BL order.")

        x_min, y_min, x_max, y_max = self.bounds
        spans = (x_max - x_min, y_max - y_min)
        if not np.isfinite((*self.bounds, *spans)).all() or min(spans) <= 0:
            raise ValueError("Enter a maximum greater than the minimum for X and Y.")

    def unit_transform(self):
        corners = np.array(self.corners, dtype=np.float32)
        unit_corners = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], dtype=np.float32)
        if self.measured_xy is not None:
            xmin, ymin, xmax, ymax = self.bounds
            unit_corners = ((np.asarray(self.measured_xy) - [xmin, ymin])
                            / [xmax - xmin, ymax - ymin]).astype(np.float32)
        return cv2.getPerspectiveTransform(corners, unit_corners)

    def homography(self):
        x_min, y_min, x_max, y_max = self.bounds
        scale_to_mat = np.array([
            [x_max - x_min, 0, x_min],
            [0, y_max - y_min, y_min],
            [0, 0, 1],
        ])
        return scale_to_mat @ self.unit_transform()

    def map_points(self, points):
        pixel_points = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pixel_points, self.homography()).reshape(-1, 2)

    def rectified_preview(self, frame, limit=720):
        x_min, y_min, x_max, y_max = self.bounds
        width, height = x_max - x_min, y_max - y_min
        largest_span = max(width, height)
        preview_width = max(2, round(width / largest_span * limit))
        preview_height = max(2, round(height / largest_span * limit))
        scale = np.diag([preview_width - 1, preview_height - 1, 1])
        return cv2.warpPerspective(frame, scale @ self.unit_transform(),
                                   (preview_width, preview_height))

    def save(self, path):
        payload = {
            "version": 2 if self.measured_xy is not None else 1,
            "camera_index": self.camera_index,
            "frame_size": {"width": self.frame_size[0], "height": self.frame_size[1]},
            "marker_dictionary": DICTIONARY_NAME,
            "mat_corners_px": dict(zip(CORNER_LABELS, self.corners)),
            "mat_bounds": dict(zip(("x_min", "y_min", "x_max", "y_max"), self.bounds)),
            "image_to_mat_homography": self.homography().tolist(),
        }
        if self.measured_xy is not None:
            payload["measured_xy"] = dict(zip(CORNER_LABELS, self.measured_xy))
        path = Path(path)
        # Write beside the destination so replacement is atomic.
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False,
            ) as stream:
                temp_path = Path(stream.name)
                json.dump(payload, stream, indent=2, allow_nan=False)
                stream.write("\n")
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        try:
            with Path(path).open(encoding="utf-8") as stream:
                data = json.load(stream)
            if data["version"] not in (1, 2):
                raise ValueError("This calibration file has an unsupported version.")
            size = data["frame_size"]
            bounds = data["mat_bounds"]
            return cls(
                camera_index=data["camera_index"],
                frame_size=(size["width"], size["height"]),
                corners=tuple(tuple(map(float, data["mat_corners_px"][label]))
                              for label in CORNER_LABELS),
                measured_xy=(tuple(tuple(map(float, data["measured_xy"][label])) for label in CORNER_LABELS)
                             if data["version"] == 2 else None),
                bounds=tuple(float(bounds[key]) for key in ("x_min", "y_min", "x_max", "y_max")),
            )
        except (KeyError, TypeError, OverflowError) as error:
            raise ValueError("This file does not contain a valid calibration.") from error
