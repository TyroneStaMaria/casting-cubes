from __future__ import annotations

import math
import random
import threading
import time

from controller import ToioController

LEFT_X_MAX = 98
RIGHT_X_MAX = 402
TOP_Y_MAX = 142
BOTTOM_Y_MAX = 358
DISTANCE_OFFSET = 50
ANGLE_OFFSET = 30
TURN_COOLDOWN_SEC = 0.6
LOOKAHEAD_DISTANCE = 85
SIDE_DISTANCE = 60
LANE_HALF_WIDTH = 35


def facing_right(theta: int) -> bool:
    true_angle = 180
    return true_angle - ANGLE_OFFSET <= theta <= true_angle + ANGLE_OFFSET


def facing_left(theta: int) -> bool:
    return (330 <= theta <= 360) or (0 <= theta <= 30)


def facing_up(theta: int) -> bool:
    true_angle = 90
    return true_angle - ANGLE_OFFSET <= theta <= true_angle + ANGLE_OFFSET


def facing_down(theta: int) -> bool:
    true_angle = 270
    return true_angle - ANGLE_OFFSET <= theta <= true_angle + ANGLE_OFFSET


def on_wall(cube) -> bool:
    return any(
        [
            facing_right(cube.theta) and cube.x >= (RIGHT_X_MAX - DISTANCE_OFFSET),
            facing_left(cube.theta) and cube.x <= (LEFT_X_MAX + DISTANCE_OFFSET),
            facing_up(cube.theta) and cube.y <= (TOP_Y_MAX + DISTANCE_OFFSET),
            facing_down(cube.theta) and cube.y >= (BOTTOM_Y_MAX - DISTANCE_OFFSET),
        ]
    )


class RandomMovementController(ToioController):
    def __init__(self, app) -> None:
        super().__init__(app)
        self._random_move_thread: threading.Thread | None = None
        self._random_move_stop = threading.Event()
        self._turn_until_by_cube_id: dict[int, float] = {}

    def get_face(self, current_theta: int) -> int | None:
        if facing_down(current_theta):
            return 180
        if facing_up(current_theta):
            return 0
        if facing_right(current_theta):
            return 90
        if facing_left(current_theta):
            return 270
        return None

    def get_turn_theta(self, current_theta: int) -> int:
        angles = [0, 90, 180, 270]
        current_face = self.get_face(current_theta)
        if current_face in angles:
            angles.remove(current_face)
        return random.choice(angles)

    def get_heading(self, theta: int) -> str:
        cardinal_angles = {
            "left": 0,
            "up": 90,
            "right": 180,
            "down": 270,
        }
        return min(
            cardinal_angles,
            key=lambda direction: min(
                abs(theta - cardinal_angles[direction]),
                360 - abs(theta - cardinal_angles[direction]),
            ),
        )

    def heading_vectors(self, heading: str) -> tuple[tuple[int, int], tuple[int, int]]:
        if heading == "right":
            return (1, 0), (0, -1)
        if heading == "left":
            return (-1, 0), (0, 1)
        if heading == "up":
            return (0, -1), (-1, 0)
        return (0, 1), (1, 0)

    def search_neighbors(self, current_cube):
        heading = self.get_heading(current_cube.theta)
        forward_vector, left_vector = self.heading_vectors(heading)
        neighbors = {
            "front": None,
            "left": None,
            "right": None,
            "rear": None,
        }

        for cube in self.app.cubes:
            if cube.id == current_cube.id or not cube.is_active:
                continue

            dx = cube.x - current_cube.x
            dy = cube.y - current_cube.y
            distance = math.hypot(dx, dy)
            forward = (dx * forward_vector[0]) + (dy * forward_vector[1])
            side = (dx * left_vector[0]) + (dy * left_vector[1])

            sector = None
            if 0 < forward <= LOOKAHEAD_DISTANCE and abs(side) <= LANE_HALF_WIDTH:
                sector = "front"
            elif 0 < side <= SIDE_DISTANCE and abs(forward) <= LANE_HALF_WIDTH:
                sector = "left"
            elif -SIDE_DISTANCE <= side < 0 and abs(forward) <= LANE_HALF_WIDTH:
                sector = "right"
            elif -LOOKAHEAD_DISTANCE <= forward < 0 and abs(side) <= LANE_HALF_WIDTH:
                sector = "rear"

            if sector is None:
                continue

            neighbor = {
                "id": cube.id,
                "x": cube.x,
                "y": cube.y,
                "theta": cube.theta,
                "dist": distance,
                "forward": forward,
                "side": side,
            }
            current = neighbors[sector]
            if current is None or distance < current["dist"]:
                neighbors[sector] = neighbor

        return neighbors

    def move(self) -> None:
        for cube in self.app.cubes:
            cube.motor(50, 50)

    def halt(self) -> None:
        for cube in self.app.cubes:
            cube.motor(0, 0)

    def random_move(self) -> None:
        while not self._random_move_stop.is_set():
            now = time.monotonic()

            for cube in self.app.cubes:
                if not cube.is_active:
                    cube.motor(0, 0)
                    continue

                if now < self._turn_until_by_cube_id.get(cube.id, 0.0):
                    continue

                turn_theta = None
                neighbors = self.search_neighbors(cube)
                if on_wall(cube) or neighbors["front"]:
                    turn_theta = self.get_turn_theta(cube.theta)

                if turn_theta is None:
                    cube.motor(75, 75)
                    continue

                cube.motor(0, 0)
                cube.target(cube.x, cube.y, turn_theta)
                cube.on_position_update(cube.x, cube.y, turn_theta)
                self._turn_until_by_cube_id[cube.id] = time.monotonic() + TURN_COOLDOWN_SEC

            time.sleep(0.1)

        self.halt()

    def start_random_move(self) -> None:
        if self._random_move_thread and self._random_move_thread.is_alive():
            return

        self._random_move_stop.clear()
        self._random_move_thread = threading.Thread(target=self.random_move, daemon=True)
        self._random_move_thread.start()

    def stop_random_move(self) -> None:
        self._random_move_stop.set()
        if self._random_move_thread and self._random_move_thread is not threading.current_thread():
            self._random_move_thread.join()
        self.halt()

    def on_stop(self) -> None:
        self.stop_random_move()

    def handle_key(self, key: str) -> bool:
        if key == "1":
            self.move()
            return True
        if key == "2":
            self.start_random_move()
            return True
        if key == "3":
            self.stop_random_move()
            return True
        if key == "4":
            self.halt()
            return True
        if key == "5":
            neighbors = {}
            for cube in self.app.cubes:
                neighbors = self.search_neighbors(cube)
            print(neighbors)
            return True
        return False
