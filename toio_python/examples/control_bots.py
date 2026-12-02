from __future__ import annotations

import threading
import time
import math

from controller import DemoController


class ControlBotsController(DemoController):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._detect_move_thread: threading.Thread | None = None
        self._detect_move_stop = threading.Event()
        self._leader_id = 0
        self._offsets: dict[int, tuple[float, float, int]] = {}
        self._last_leader_led_refresh = 0.0

    def _rotate(self, x: float, y: float, theta_deg: int) -> tuple[float, float]:
        theta = math.radians(theta_deg)
        return (
            x * math.cos(theta) - y * math.sin(theta),
            x * math.sin(theta) + y * math.cos(theta),
        )

    def _set_leader(self, cube_id: int) -> None:
        previous_leader_id = self._leader_id
        self._leader_id = cube_id

        leader = self.app.cubes[self._leader_id]
        self._offsets = {
            cube.id: (cube.x - leader.x, cube.y - leader.y, cube.theta - leader.theta)
            for cube in self.app.cubes
            if cube.id != leader.id
        }

        if previous_leader_id != self._leader_id:
            self.app.cubes[previous_leader_id].led(10, 0, 0, 0)

        self._refresh_leader_led(force=True)
        print(f"Leader set to cube {cube_id}")

    def _refresh_leader_led(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_leader_led_refresh < 0.5:
            return

        self.app.cubes[self._leader_id].led(10, 0, 255, 0)
        self._last_leader_led_refresh = now

    def detect_move(self):
        leader = self.app.cubes[self._leader_id]
        last_pose = (leader.x, leader.y, leader.theta)

        while not self._detect_move_stop.is_set():
            if leader.id != self._leader_id:
                leader = self.app.cubes[self._leader_id]
                last_pose = (leader.x, leader.y, leader.theta)

            self._refresh_leader_led()

            lx, ly, ltheta = leader.x, leader.y, leader.theta

            moved = math.hypot(lx - last_pose[0], ly - last_pose[1]) > 5
            turned = abs(((ltheta - last_pose[2] + 180) % 360) - 180) > 8

            if moved or turned:
                for cube in self.app.cubes:
                    if cube.id == leader.id:
                        continue

                    ox, oy, otheta = self._offsets[cube.id]
                    rx, ry = self._rotate(ox, oy, ltheta)
                    x, y, theta = last_pose
                    # target_x = int(rx-lx)
                    dx = lx - x
                    dy = ly - y
                    cube.velocity_target(cube.x + dx * 1.5, cube.y + dy * 1.5)

                last_pose = (lx, ly, ltheta)

            time.sleep(0.05)

    def start_detect_move(self) -> None:
        if self._detect_move_thread and self._detect_move_thread.is_alive():
            return

        self._set_leader(self._leader_id)
        self._detect_move_stop.clear()
        self._detect_move_thread = threading.Thread(target=self.detect_move, daemon=True)
        self._detect_move_thread.start()

    def stop_detect_move(self) -> None:
        self._detect_move_stop.set()
        if self._detect_move_thread:
            self._detect_move_thread.join(timeout=0.3)
        self.app.cubes[self._leader_id].led(10, 0, 0, 0)
        for cube in self.app.cubes:
            if cube.id != self._leader_id:
                cube.motor(0, 0, 50)

    def button_down(self, cube_id: int) -> None:
        self._set_leader(cube_id)

    def on_start(self) -> None:
        self._set_leader(self._leader_id)
        self.start_detect_move()
