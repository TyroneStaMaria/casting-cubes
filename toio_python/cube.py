from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Protocol


ACTIVE_TIMEOUT_MS = 1500


class CubeApp(Protocol):
    def now_ms(self) -> float: ...

    def button_down(self, cube_id: int) -> None: ...

    def button_up(self, cube_id: int) -> None: ...

    def collision(self, cube_id: int) -> None: ...

    def double_tap(self, cube_id: int) -> None: ...

    def motor_basic(self, cube_id: int, left_speed: int, right_speed: int) -> None: ...

    def motor_duration(self, cube_id: int, left_speed: int, right_speed: int, duration: int) -> None: ...

    def motor_target(
        self,
        cube_id: int,
        control: int,
        timeout: int,
        mode: int,
        maxspeed: int,
        speedchange: int,
        x: int,
        y: int,
        theta: int,
    ) -> None: ...

    def motor_multi_target(
        self,
        cube_id: int,
        control: int,
        timeout: int,
        mode: int,
        maxspeed: int,
        speedchange: int,
        targets: list[list[int]],
    ) -> None: ...

    def motor_acceleration(
        self,
        cube_id: int,
        speed: int,
        accel: int,
        rotate_velocity: int,
        rotate_dir: int,
        direction: int,
        priority: int,
        duration: int,
    ) -> None: ...

    def light_led(self, cube_id: int, duration: int, red: int, green: int, blue: int) -> None: ...

    def light_led_sequence(self, cube_id: int, repetitions: int, lights: list[list[int]]) -> None: ...

    def sound_effect(self, cube_id: int, soundeffect: int, volume: int) -> None: ...

    def sound_midi(self, cube_id: int, duration: int, note_id: int, volume: int) -> None: ...

    def sound_midi_sequence(self, cube_id: int, repetitions: int, notes: list[list[int]]) -> None: ...

    def motor_target_velocity(self, cube_id: int, x: int, y: int, vx: float, vy: float) -> bool: ...


@dataclass
class Cube:
    app: CubeApp
    id: int
    is_active: bool = False
    last_update_ms: float = field(default_factory=lambda: time.time() * 1000.0)

    x: int = 0
    y: int = 0
    theta: int = 0
    ready: bool = False

    target_x: int = 0
    target_y: int = 0

    velocity_x: int = 0
    velocity_y: int = 0
    velocity_time_ms: float = 0.0

    battery: int = 0
    button_down_state: bool = False

    is_horizontal: bool = False
    collision: bool = False
    double_tap_state: bool = False
    posture: int = 0
    shake: int = 0

    mag_state: int = 0
    mag_strength: int = 0
    magx: int = 0
    magy: int = 0
    magz: int = 0

    roll: int = 0
    pitch: int = 0
    yaw: int = 0

    qx: int = 0
    qy: int = 0
    qw: int = 0
    qz: int = 0

    def check_active(self, now_ms: float) -> None:
        if self.is_active and self.last_update_ms < now_ms - ACTIVE_TIMEOUT_MS:
            self.is_active = False

    def on_position_update(self, upx: int, upy: int, uptheta: int) -> None:
        self.x = upx
        self.y = upy
        self.theta = uptheta
        self.last_update_ms = self.app.now_ms()
        self.is_active = True

    def on_battery_update(self, upbatt: int) -> None:
        self.battery = upbatt

    def on_motion_update(
        self,
        flatness: int,
        hit: int,
        double_tap: int,
        face_up: int,
        shake_level: int,
    ) -> None:
        self.is_horizontal = flatness == 1
        self.collision = hit == 1
        self.double_tap_state = double_tap == 1
        self.posture = face_up
        self.shake = shake_level

        if self.collision:
            self.on_collision()
        if self.double_tap_state:
            self.on_double_tap()

    def on_magnetic_update(self, up_state: int, up_strength: int, upx: int, upy: int, upz: int) -> None:
        self.mag_state = up_state
        self.mag_strength = up_strength
        self.magx = upx
        self.magy = upy
        self.magz = upz

    def on_posture_euler_update(self, uproll: int, uppitch: int, upyaw: int) -> None:
        self.roll = uproll
        self.pitch = uppitch
        self.yaw = upyaw

    def on_posture_quaternion_update(self, upw: int, upx: int, upy: int, upz: int) -> None:
        self.qw = upw
        self.qx = upx
        self.qy = upy
        self.qz = upz

    def on_button_down(self) -> None:
        self.app.button_down(self.id)
        self.button_down_state = True

    def on_button_up(self) -> None:
        self.app.button_up(self.id)
        self.button_down_state = False

    def on_collision(self) -> None:
        self.app.collision(self.id)

    def on_double_tap(self) -> None:
        self.app.double_tap(self.id)

    def on_motor_response(self, control: int, response: int) -> None:
        if response == 0:
            self.ready = True

    def motor(self, left_speed: int, right_speed: int, duration: int | None = None) -> None:
        if duration is None:
            self.app.motor_basic(self.id, left_speed, right_speed)
        else:
            self.app.motor_duration(self.id, left_speed, right_speed, duration)

    def target(self, *args: int) -> None:
        if len(args) == 3:
            x, y, theta = args
            self.app.motor_target(self.id, 0, 5, 0, 80, 0, x, y, theta)
        elif len(args) == 4:
            mode, x, y, theta = args
            self.app.motor_target(self.id, 0, 5, mode, 80, 0, x, y, theta)
        elif len(args) == 8:
            control, timeout, mode, maxspeed, speedchange, x, y, theta = args
            self.app.motor_target(
                self.id,
                control,
                timeout,
                mode,
                maxspeed,
                speedchange,
                x,
                y,
                theta,
            )
        else:
            raise TypeError("target expects 3, 4, or 8 integer arguments")

        self.ready = False
        self.target_x = args[-3]
        self.target_y = args[-2]

    def velocity_target(self, x: int, y: int) -> bool:
        now_ms = self.app.now_ms()
        if self.velocity_time_ms == 0.0:
            self.velocity_x = x
            self.velocity_y = y
            self.velocity_time_ms = now_ms
            return False

        elapsed_ms = max(1.0, now_ms - self.velocity_time_ms)
        vx = (self.velocity_x - x) / elapsed_ms
        vy = (self.velocity_y - y) / elapsed_ms

        value = self.app.motor_target_velocity(self.id, x, y, vx, vy)
        self.velocity_x = x
        self.velocity_y = y
        self.velocity_time_ms = now_ms
        return value

    def accelerate(
        self,
        speed: int,
        acc: int,
        rotate_velocity: int,
        rotate_dir: int,
        direction: int,
        priority: int,
        duration: int,
    ) -> None:
        self.app.motor_acceleration(
            self.id,
            speed,
            acc,
            rotate_velocity,
            rotate_dir,
            direction,
            priority,
            duration,
        )

    def multi_target(self, *args: object) -> None:
        if len(args) == 2:
            mode, targets = args
            self.app.motor_multi_target(self.id, 0, 5, int(mode), 80, 0, self._normalize_targets(targets))
        elif len(args) == 6:
            control, timeout, mode, maxspeed, speedchange, targets = args
            self.app.motor_multi_target(
                self.id,
                int(control),
                int(timeout),
                int(mode),
                int(maxspeed),
                int(speedchange),
                self._normalize_targets(targets),
            )
        else:
            raise TypeError("multi_target expects 2 or 6 arguments")

    def led(self, *args: object) -> None:
        if len(args) == 4:
            duration, red, green, blue = args
            self.app.light_led(self.id, int(duration), int(red), int(green), int(blue))
        elif len(args) == 2:
            repetitions, lights = args
            self.app.light_led_sequence(self.id, int(repetitions), self._normalize_color_steps(lights))
        else:
            raise TypeError("led expects 4 integers or repetitions plus a light sequence")

    def sound(self, soundeffect: int, volume: int) -> None:
        self.app.sound_effect(self.id, soundeffect, volume)

    def midi(self, *args: object) -> None:
        if len(args) == 3:
            duration, note_id, volume = args
            self.app.sound_midi(self.id, int(duration), int(note_id), int(volume))
        elif len(args) == 2:
            repetitions, notes = args
            self.app.sound_midi_sequence(self.id, int(repetitions), self._normalize_note_steps(notes))
        else:
            raise TypeError("midi expects 3 integers or repetitions plus a note sequence")

    def distance(self, ox: float, oy: float) -> float:
        return math.hypot(self.x - ox, self.y - oy)

    def distance_x(self, ox: float) -> float:
        return ox - self.x

    def distance_y(self, oy: float) -> float:
        return oy - self.y

    @staticmethod
    def _normalize_targets(targets: object) -> list[list[int]]:
        normalized: list[list[int]] = []
        for target in targets:  # type: ignore[assignment]
            row = [int(value) for value in target]
            if len(row) not in (2, 3):
                raise ValueError("targets must contain [x, y] or [x, y, theta]")
            if len(row) == 2:
                row.append(0)
            normalized.append(row)
        return normalized

    @staticmethod
    def _normalize_color_steps(lights: object) -> list[list[int]]:
        normalized: list[list[int]] = []
        for light in lights:  # type: ignore[assignment]
            row = [int(value) for value in light]
            if len(row) != 4:
                raise ValueError("lights must contain [duration, red, green, blue]")
            normalized.append(row)
        return normalized

    @staticmethod
    def _normalize_note_steps(notes: object) -> list[list[int]]:
        normalized: list[list[int]] = []
        for note in notes:  # type: ignore[assignment]
            row = [int(value) for value in note]
            if len(row) not in (2, 3):
                raise ValueError("notes must contain [duration, note] or [duration, note, volume]")
            if len(row) == 2:
                row.append(255)
            normalized.append(row)
        return normalized
