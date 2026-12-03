from __future__ import annotations

import random
import time

from controller import ToioController


class RandomMotorBasicController(ToioController):
    """Random wheel commands without position feedback or a mat."""

    def __init__(self, app) -> None:
        super().__init__(app)
        self.moving = False
        self._next_change: dict[int, float] = {}

    def start_random_move(self) -> None:
        if not self.moving:
            self._next_change.clear()
            self.moving = True

    def stop_random_move(self) -> None:
        self.moving = False
        self._next_change.clear()
        for cube in self.app.cubes:
            self.app.motor_basic(cube.id, 0, 0)

    def on_tick(self) -> None:
        if not self.moving:
            return
        now = time.monotonic()
        for cube in self.app.cubes:
            # is_active tracks mat sightings, not Bluetooth connectivity.
            if now >= self._next_change.get(cube.id, 0.0):
                left, right = random.choice(((30, 30), (40, 25), (25, 40), (-25, 25), (25, -25)))
                self.app.motor_basic(cube.id, left, right)
                self._next_change[cube.id] = now + random.uniform(0.4, 1.2)

    def on_stop(self) -> None:
        self.stop_random_move()

    def handle_key(self, key: str) -> bool:
        if key == "2":
            self.start_random_move()
        elif key in {"3", "4"}:
            self.stop_random_move()
        else:
            return False
        return True
