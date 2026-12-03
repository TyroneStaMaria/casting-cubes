"""Select and translate a group with two pinch gestures."""

import cv2
import numpy as np

from ..ui.cursor import CursorView
from ..vision.hand_tracking import find_hand, fingertip


class GroupGesture:
    def __init__(self, bounds):
        self.bounds = bounds
        self.selected = {}
        self.armed = False
        self.anchor = None
        self.lasso = []
        self.starts = {}
        self.targets = {}
        self.message = "Open your hand, then pinch and trace around the cubes."

    def cancel(self):
        self.anchor = None
        self.lasso.clear()
        self.starts.clear()
        self.targets.clear()
        self.armed = False

    def clear(self):
        for cube in self.selected.values():
            cube.led(0, 0, 0, 0)
        self.selected.clear()
        self.cancel()

    def inside(self, target):
        x, y = target
        left, top, right, bottom = self.bounds
        return left <= x <= right and top <= y <= bottom

    def update(self, point, gap, active):
        if point is None:
            self.cancel()
            self.message = "Show an open hand to start a new drag."
            return
        if self.selected.keys() - active.keys():
            self.cancel()
            self.message = "Waiting for selected cubes. Press R to select again."
            return

        # Use separate thresholds to keep small finger movements from ending a pinch.
        if self.anchor is None:
            if gap >= 0.50 and not self.armed:
                self.armed = True
                self.message = ("Pinch and drag to move the selected cubes." if self.selected
                                else "Pinch and trace around the cubes.")
            if not self.armed or gap > 0.30:
                return
            self.anchor = point
            self.starts = {i: (cube.x, cube.y) for i, cube in self.selected.items()}

        if gap < 0.50:
            self.update_drag(point)
        else:
            self.finish_drag(active)

    def update_drag(self, point):
        if not self.selected:
            vertex = tuple(point)
            if not self.lasso or self.lasso[-1] != vertex:
                self.lasso.append(vertex)
            self.message = "Trace around the cubes. Release to select."
            return
        dx, dy = (round(value) for value in point - self.anchor)
        self.targets = {i: (x + dx, y + dy) for i, (x, y) in self.starts.items()}
        invalid = [str(i) for i, target in self.targets.items() if not self.inside(target)]
        if invalid:
            self.message = "Outside mat: cube " + ", ".join(invalid)
        else:
            self.message = "Release to move."

    def finish_drag(self, active):
        # Use the last displayed position because opening the hand can shift the fingertip.
        if not self.selected:
            contour = np.asarray(self.lasso, dtype=np.float32)
            if len(contour) >= 3 and cv2.contourArea(cv2.convexHull(contour)) > 0:
                self.selected = {
                    i: cube for i, cube in active.items()
                    if cv2.pointPolygonTest(contour, (cube.x, cube.y), False) >= 0
                }
            for cube in self.selected.values():
                cube.led(0, 0, 180, 255)
            self.message = (f"{len(self.selected)} selected. Pinch and drag to move."
                            if self.selected else "No cubes selected. Try again.")
        elif all(self.inside(target) for target in self.targets.values()):
            for i, target in self.targets.items():
                cube = self.selected[i]
                cube.target(*target, cube.theta)
            self.message = "Targets sent. Press R to select another group."
        else:
            self.message = "Move canceled. Pinch and drag again."
        self.cancel()
        self.armed = True


class GroupView(CursorView):
    def __init__(self, root, capture, calibration, landmarker, app):
        super().__init__(root, capture, calibration, landmarker)
        root.title("toio Select and Move")
        self.app = app
        self.gesture = GroupGesture(calibration.bounds)
        self.to_image = np.linalg.inv(calibration.homography())
        root.bind("<KeyPress-r>", self.reset)
        root.bind("<KeyPress-R>", self.reset)

    def reset(self, _event):
        self.gesture.clear()
        self.gesture.message = "Open your hand, then pinch and trace around the cubes."

    def camera_frame_lost(self):
        self.gesture.cancel()
        self.preview.show(None)

    def show_frame(self, frame):
        hand = find_hand(self.landmarker, frame)
        tip = fingertip(hand)
        saved_size = np.array(self.calibration.frame_size) - 1
        live_size = np.array(frame.shape[1::-1]) - 1
        point = None
        gap = None
        if tip is not None:
            thumb, index_base, little_base = [np.array([hand[i].x, hand[i].y])
                                               for i in (4, 5, 17)]
            palm = np.linalg.norm((index_base - little_base) * live_size)
            if palm > 1 and np.all((thumb >= 0) & (thumb <= 1)):
                gap = np.linalg.norm((tip - thumb) * live_size) / palm
                point = self.calibration.map_points([tip * saved_size])[0]

        self.app.refresh()
        active = {cube.id: cube for cube in self.app.cubes if cube.is_active}
        gesture = self.gesture
        gesture.update(point, gap, active)

        def pixel(xy):
            saved = cv2.perspectiveTransform(np.float64([[xy]]), self.to_image)[0, 0]
            return tuple(np.rint(saved * live_size / saved_size).astype(int))

        cyan = (255, 180, 0)
        for i, cube in active.items():
            center = pixel((cube.x, cube.y))
            color = cyan if i in gesture.selected else (255, 255, 255)
            cv2.circle(frame, center, 12, color, 2)
            cv2.putText(frame, str(i), center, cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
        if len(gesture.lasso) >= 2:
            contour = np.float64([gesture.lasso])
            saved = cv2.perspectiveTransform(contour, self.to_image)
            pixels = np.rint(saved * live_size / saved_size).astype(np.int32)
            cv2.polylines(frame, pixels, True, cyan, 3)
        for i, target in gesture.targets.items():
            color = cyan if gesture.inside(target) else (0, 0, 255)
            cv2.line(frame, pixel(gesture.starts[i]), pixel(target), color, 2)
            cv2.drawMarker(frame, pixel(target), color, markerSize=25, thickness=3)

        self.preview.show(frame, fingertip=tip * live_size if point is not None else None)
        self.status.set(f"{len(active)} cubes on mat   |   {gesture.message}")
