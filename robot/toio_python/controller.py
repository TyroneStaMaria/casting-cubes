from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from toio_processing_app import ToioProcessingApp


class ToioController:
    def __init__(self, app: "ToioProcessingApp") -> None:
        self.app = app
        self.app.set_event_handler(self)

    def on_start(self) -> None:
        pass

    def on_tick(self) -> None:
        pass

    def on_stop(self) -> None:
        pass

    def handle_command(self, command: str) -> bool:
        return False

    def handle_key(self, key: str) -> bool:
        return False

    def mouse_pressed(self, mouse_x: int, mouse_y: int) -> bool:
        return False

    def mouse_released(self) -> None:
        pass

    def button_down(self, cube_id: int) -> None:
        print(f"Cube {cube_id}: Button Pressed!")

    def button_up(self, cube_id: int) -> None:
        print(f"Cube {cube_id}: Button Released!")

    def collision(self, cube_id: int) -> None:
        print(f"Cube {cube_id}: Collision Detected!")

    def double_tap(self, cube_id: int) -> None:
        print(f"Cube {cube_id}: Double Tap Detected!")

    def new_target(self, positions: Sequence[Sequence[int]]) -> None:
        if not self.app.cubes:
            return
        self.app.cubes[0].multi_target(0, positions)


class DemoController(ToioController):
    def handle_key(self, key: str) -> bool:
        if not self.app.cubes:
            return False

        cube = self.app.cubes[0]
        if key == "1":
            cube.motor(115, 115, 5)
        elif key == "2":
            cube.target(200, 200, 270)
        elif key == "3":
            targets = [[200, 200], [200, 300, 90], [300, 300], [300, 200, 270], [200, 200, 180]]
            cube.multi_target(0, targets)
        elif key == "4":
            cube.led(100, 255, 255, 255)
        elif key == "5":
            lights = [[30, 0, 255, 0], [30, 0, 0, 255]]
            cube.led(5, lights)
        elif key == "6":
            cube.sound(2, 255)
        elif key == "7":
            cube.midi(10, 69, 255)
        elif key == "8":
            notes = [
                [30, 64, 20],
                [30, 63, 20],
                [30, 64, 20],
                [30, 63, 20],
                [30, 64, 20],
                [30, 63, 20],
                [30, 59, 20],
                [30, 62, 20],
                [30, 60, 20],
                [30, 57, 20],
            ]
            cube.midi(1, notes)
        else:
            return False
        return True

    def mouse_pressed(self, mouse_x: int, mouse_y: int) -> bool:
        if not self.app.cubes:
            return False

        if (
            mouse_x > 45
            and mouse_x < self.app.mat_dimension[2] - self.app.x_offset
            and mouse_y > 45
            and mouse_y < self.app.mat_dimension[3] - self.app.y_offset
        ):
            self.app.cubes[0].target(mouse_x, mouse_y, 0)
            return True
        return False
