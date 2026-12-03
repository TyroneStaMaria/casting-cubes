from __future__ import annotations

import queue
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from controller import ToioController
    from toio_processing_app import ToioProcessingApp


class ToioRunner:
    def __init__(
        self,
        app: "ToioProcessingApp",
        controller: "ToioController",
        *,
        framerate: int = 30,
        print_state: bool = False,
        state_log_interval: float = 0.5,
        interactive: bool = False,
        wait_for_connections: bool = False,
        startup_key: str | None = None,
    ) -> None:
        self.app = app
        self.controller = controller
        self.framerate = framerate
        self.print_state = print_state
        self.state_log_interval = state_log_interval
        self.interactive = interactive
        self.wait_for_connections = wait_for_connections
        self.startup_key = startup_key

        self.command_queue: queue.Queue[str] = queue.Queue()
        self._last_state_log = 0.0
        self._stdin_thread: threading.Thread | None = None
        self._started = False
        self._stopped = False

    def start(self) -> None:
        if self._started:
            return

        self.app.start()
        if self.wait_for_connections:
            self.app.wait_for_connections()
        self.controller.on_start()
        if self.startup_key is not None:
            self.handle_key(self.startup_key)
        if self.interactive:
            self.start_stdin_thread()

        self._started = True

    def stop(self) -> None:
        if self._stopped:
            return

        self._stopped = True
        try:
            self.controller.on_stop()
        finally:
            self.app.stop()

    def run(self) -> None:
        self.start()

        frame_time = 1.0 / max(1, self.framerate)
        next_frame = time.perf_counter()

        try:
            while self.app.running:
                self.tick()
                next_frame += frame_time
                time.sleep(max(0.0, next_frame - time.perf_counter()))
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def tick(self) -> None:
        self.app.refresh()
        self._drain_commands()
        self.controller.on_tick()

        if self.print_state and time.monotonic() - self._last_state_log >= self.state_log_interval:
            self._last_state_log = time.monotonic()
            self.app.print_active_cubes()

    def queue_command(self, command: str) -> None:
        self.command_queue.put(command)

    def handle_command(self, command: str) -> None:
        command = command.strip()
        if not command:
            return

        if command in {str(index) for index in range(1, 9)}:
            if not self.controller.handle_key(command):
                print(f"Unhandled key: {command}")
            return

        parts = command.split()
        name = parts[0].lower()
        if name == "click" and len(parts) == 3:
            try:
                handled = self.controller.mouse_pressed(int(parts[1]), int(parts[2]))
            except ValueError:
                print(f"Invalid click command: {command}")
                return
            if not handled:
                print(f"Ignored click outside mat bounds: {command}")
        elif name == "state":
            self.app.print_active_cubes()
        elif name == "quit":
            self.request_stop()
        elif not self.controller.handle_command(command):
            print(f"Unknown command: {command}")

    def handle_key(self, key: str) -> None:
        if not self.controller.handle_key(key):
            print(f"Unhandled key: {key}")

    def mouse_pressed(self, mouse_x: int, mouse_y: int) -> None:
        self.controller.mouse_pressed(mouse_x, mouse_y)

    def mouse_released(self) -> None:
        self.controller.mouse_released()

    def request_stop(self) -> None:
        self.app.running = False

    def start_stdin_thread(self) -> None:
        if self._stdin_thread is not None and self._stdin_thread.is_alive():
            return

        def reader() -> None:
            while self.app.running:
                try:
                    command = input().strip()
                except EOFError:
                    self.queue_command("quit")
                    break
                self.queue_command(command)

        self._stdin_thread = threading.Thread(target=reader, daemon=True)
        self._stdin_thread.start()

    def _drain_commands(self) -> None:
        while True:
            try:
                command = self.command_queue.get_nowait()
            except queue.Empty:
                break
            self.handle_command(command)
