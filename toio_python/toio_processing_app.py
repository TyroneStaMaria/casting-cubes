from __future__ import annotations

import json
import math
import threading
import time
from typing import Iterable, Protocol, Sequence

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient

from cube import Cube


class ToioEventHandler(Protocol):
    def button_down(self, cube_id: int) -> None: ...

    def button_up(self, cube_id: int) -> None: ...

    def collision(self, cube_id: int) -> None: ...

    def double_tap(self, cube_id: int) -> None: ...

    def new_target(self, positions: Sequence[Sequence[int]]) -> None: ...


class ToioProcessingApp:
    def __init__(
        self,
        n_cubes: int = 3,
        cubes_per_host: int = 12,
        max_motor_speed: int = 115,
        mat_dimension: Sequence[int] = (45, 45, 455, 455),
        listen_host: str = "0.0.0.0",
        listen_port: int = 3333,
        send_host: str = "127.0.0.1",
        send_port: int = 3334,
        event_handler: ToioEventHandler | None = None,
    ) -> None:
        self.n_cubes = n_cubes
        self.cubes_per_host = cubes_per_host
        self.max_motor_speed = max_motor_speed
        self.mat_dimension = tuple(int(value) for value in mat_dimension)
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.send_host = send_host
        self.send_port = send_port
        self.event_handler = event_handler

        self.x_offset = self.mat_dimension[0] - 45
        self.y_offset = self.mat_dimension[1] - 45

        self.cubes = [Cube(self, cube_id) for cube_id in range(self.n_cubes)]
        self.osc_client = SimpleUDPClient(self.send_host, self.send_port)

        self.dispatcher = Dispatcher()
        self.dispatcher.map("/position", self._handle_position)
        self.dispatcher.map("/battery", self._handle_battery)
        self.dispatcher.map("/motion", self._handle_motion)
        self.dispatcher.map("/magnetic", self._handle_magnetic)
        self.dispatcher.map("/postureeuler", self._handle_posture_euler)
        self.dispatcher.map("/posturequaternion", self._handle_posture_quaternion)
        self.dispatcher.map("/button", self._handle_button)
        self.dispatcher.map("/motorresponse", self._handle_motor_response)
        self.dispatcher.map("/light-led", self._handle_light_led)
        self.dispatcher.map("/new-target", self._handle_new_target)

        self.server: ThreadingOSCUDPServer | None = None
        self.server_thread: threading.Thread | None = None
        self.running = False

    @staticmethod
    def now_ms() -> float:
        return time.time() * 1000.0

    def set_event_handler(self, event_handler: ToioEventHandler | None) -> None:
        self.event_handler = event_handler

    def start(self) -> None:
        if self.running:
            return

        self.server = ThreadingOSCUDPServer((self.listen_host, self.listen_port), self.dispatcher)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.running = True

    def stop(self) -> None:
        self.running = False
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        if self.server_thread is not None:
            self.server_thread.join(timeout=1.0)
            self.server_thread = None

    def refresh(self) -> None:
        now_ms = self.now_ms()
        for cube in self.cubes:
            cube.check_active(now_ms)

    def wait_for_connections(self, poll_interval: float = 0.5) -> None:
        for cube_id in range(self.n_cubes):
            while self.running:
                cube = self.cubes[cube_id]
                cube.check_active(self.now_ms())
                if cube.is_active:
                    break
                print(f"Waiting for cube {cube_id}")
                time.sleep(poll_interval)
        print("Connection Check Passed.")

    def print_active_cubes(self) -> None:
        active = [cube for cube in self.cubes if cube.is_active]
        if not active:
            print("No active cubes")
            return

        payload = ", ".join(
            f"#{cube.id} x={cube.x} y={cube.y} theta={cube.theta} batt={cube.battery}"
            for cube in active
        )
        print(payload)

    def button_down(self, cube_id: int) -> None:
        if self.event_handler is not None:
            self.event_handler.button_down(cube_id)

    def button_up(self, cube_id: int) -> None:
        if self.event_handler is not None:
            self.event_handler.button_up(cube_id)

    def collision(self, cube_id: int) -> None:
        if self.event_handler is not None:
            self.event_handler.collision(cube_id)

    def double_tap(self, cube_id: int) -> None:
        if self.event_handler is not None:
            self.event_handler.double_tap(cube_id)

    def motor_basic(self, cube_id: int, leftspeed: int, rightspeed: int) -> None:
        self._send_cube_message(
            cube_id,
            "/motorbasic",
            [self._direction(leftspeed), leftspeed, self._direction(rightspeed), rightspeed],
        )

    def motor_duration(self, cube_id: int, leftspeed: int, rightspeed: int, duration: int) -> None:
        self._send_cube_message(
            cube_id,
            "/motorduration",
            [self._direction(leftspeed), leftspeed, self._direction(rightspeed), rightspeed, duration],
        )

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
    ) -> None:
        self._send_cube_message(
            cube_id,
            "/motortarget",
            [control, timeout, mode, maxspeed, speedchange, x, y, theta],
        )

    def motor_multi_target(
        self,
        cube_id: int,
        control: int,
        timeout: int,
        mode: int,
        maxspeed: int,
        speedchange: int,
        targets: Sequence[Sequence[int]],
    ) -> None:
        payload = [control, timeout, mode, maxspeed, speedchange]
        for target in targets:
            row = [int(value) for value in target]
            if len(row) == 2:
                row.append(0)
            payload.extend(row)
        self._send_cube_message(cube_id, "/multitarget", payload)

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
    ) -> None:
        self._send_cube_message(
            cube_id,
            "/motoracceleration",
            [speed, accel, rotate_velocity, rotate_dir, direction, priority, duration],
        )

    def light_led(self, cube_id: int, duration: int, red: int, green: int, blue: int) -> None:
        self._send_cube_message(cube_id, "/led", [duration, red, green, blue])

    def light_led_sequence(self, cube_id: int, repetitions: int, lights: Sequence[Sequence[int]]) -> None:
        payload = [repetitions, len(lights)]
        for duration, red, green, blue in lights:
            payload.extend([duration, 1, 1, red, green, blue])
        self._send_cube_message(cube_id, "/led", payload)

    def sound_effect(self, cube_id: int, soundeffect: int, volume: int) -> None:
        self._send_cube_message(cube_id, "/sound", [soundeffect, volume])

    def sound_midi(self, cube_id: int, duration: int, note_id: int, volume: int) -> None:
        self._send_cube_message(cube_id, "/midi", [duration, note_id, volume])

    def sound_midi_sequence(self, cube_id: int, repetitions: int, notes: Sequence[Sequence[int]]) -> None:
        payload = [repetitions, len(notes)]
        for note in notes:
            row = [int(value) for value in note]
            if len(row) == 2:
                row.append(255)
            payload.extend(row)
        self._send_cube_message(cube_id, "/midi", payload)

    def motion_request(self, cube_id: int | Iterable[int]) -> None:
        self._broadcast_sensor_request(cube_id, "/motion")

    def magnetic_request(self, cube_id: int | Iterable[int]) -> None:
        self._broadcast_sensor_request(cube_id, "/magnetic")

    def posture_request(self, cube_id: int | Iterable[int], euler: bool = True) -> None:
        path = "/postureeuler" if euler else "/posturequaternion"
        self._broadcast_sensor_request(cube_id, path)

    def motor_target_velocity(self, cube_id: int, x: int, y: int, vx: float, vy: float) -> bool:
        cube = self.cubes[cube_id]
        if not cube.is_active:
            return False

        angle_to_target = math.atan2(y - cube.y, x - cube.x)
        this_angle = math.radians(cube.theta)
        diff_angle = self._normalize_angle(this_angle - angle_to_target)

        if abs(diff_angle) > math.pi / 2.0:
            fraction = math.cos(diff_angle)
            if diff_angle > 0:
                left = math.floor(self.max_motor_speed * (fraction**2))
                right = self.max_motor_speed
            else:
                left = self.max_motor_speed
                right = math.floor(self.max_motor_speed * (fraction**2))
        else:
            fraction = -math.cos(diff_angle)
            if diff_angle > 0:
                left = -math.floor(self.max_motor_speed * (fraction**2))
                right = -self.max_motor_speed
            else:
                left = -self.max_motor_speed
                right = -math.floor(self.max_motor_speed * (fraction**2))

        velocity_integrate = math.hypot(vx, vy)
        aim_motor_speed = velocity_integrate / 2.0
        aa = -aim_motor_speed if left < 0 else aim_motor_speed

        distance_factor = min(cube.distance(x, y) / 50.0, 1.0)
        if distance_factor < 0.15:
            cube.motor(0, 0)

        left_value = self._constrain(aa + (left * distance_factor), -self.max_motor_speed, self.max_motor_speed)
        right_value = self._constrain(aa + (right * distance_factor), -self.max_motor_speed, self.max_motor_speed)
        cube.motor(int(left_value), int(right_value), 50)
        return False

    def _broadcast_sensor_request(self, cube_id: int | Iterable[int], path: str) -> None:
        ids = [cube_id] if isinstance(cube_id, int) else list(cube_id)
        for current_id in ids:
            self._send_cube_message(current_id, path, [])

    def _send_cube_message(self, cube_id: int, address: str, payload: Sequence[int]) -> None:
        host_id = cube_id // self.cubes_per_host
        if host_id != 0:
            raise ValueError(
                "This standalone port currently targets a single OSC host. "
                f"Cube {cube_id} maps to host {host_id}."
            )
        actual_cube_id = cube_id % self.cubes_per_host
        self.osc_client.send_message(address, [actual_cube_id, *payload])

    def _cube_from_host(self, host_id: int, relative_id: int) -> Cube | None:
        cube_id = self.cubes_per_host * host_id + relative_id
        if 0 <= cube_id < len(self.cubes):
            return self.cubes[cube_id]
        return None

    def _handle_position(
        self,
        _address: str,
        host_id: int,
        relid: int,
        posx: int,
        posy: int,
        postheta: int,
        *_rest: object,
    ) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_position_update(int(posx), int(posy), int(postheta))

    def _handle_battery(self, _address: str, host_id: int, relid: int, battery: int) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_battery_update(int(battery))

    def _handle_motion(
        self,
        _address: str,
        host_id: int,
        relid: int,
        flatness: int,
        hit: int,
        double_tap: int,
        face_up: int,
        shake_level: int,
    ) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_motion_update(
                int(flatness),
                int(hit),
                int(double_tap),
                int(face_up),
                int(shake_level),
            )

    def _handle_magnetic(
        self,
        _address: str,
        host_id: int,
        relid: int,
        state: int,
        strength: int,
        forcex: int,
        forcey: int,
        forcez: int,
    ) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_magnetic_update(int(state), int(strength), int(forcex), int(forcey), int(forcez))

    def _handle_posture_euler(self, _address: str, host_id: int, relid: int, roll: int, pitch: int, yaw: int) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_posture_euler_update(int(roll), int(pitch), int(yaw))

    def _handle_posture_quaternion(
        self,
        _address: str,
        host_id: int,
        relid: int,
        w: int,
        x: int,
        y: int,
        z: int,
    ) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_posture_quaternion_update(int(w), int(x), int(y), int(z))

    def _handle_button(self, _address: str, host_id: int, relid: int, press_value: int) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is None:
            return
        if int(press_value) == 0:
            cube.on_button_up()
        else:
            cube.on_button_down()

    def _handle_motor_response(self, _address: str, host_id: int, relid: int, control: int, response: int) -> None:
        cube = self._cube_from_host(int(host_id), int(relid))
        if cube is not None:
            cube.on_motor_response(int(control), int(response))

    def _handle_light_led(self, _address: str, *_args: object) -> None:
        return None

    def _handle_new_target(self, _address: str, json_string: str) -> None:
        if self.event_handler is None:
            return

        positions = json.loads(json_string)
        targets: list[list[int]] = []
        for position in positions:
            targets.append(
                [
                    int(position["x"]),
                    int(position["y"]),
                    int(position.get("theta", 0)),
                ]
            )
        self.event_handler.new_target(targets)

    @staticmethod
    def _direction(speed: int) -> int:
        return 0x01 if speed < 0 else 0x02

    @staticmethod
    def _normalize_angle(angle: float) -> float:
        while angle > math.pi:
            angle -= math.tau
        while angle < -math.pi:
            angle += math.tau
        return angle

    @staticmethod
    def _constrain(value: float, minimum: float, maximum: float) -> float:
        return max(minimum, min(maximum, value))
