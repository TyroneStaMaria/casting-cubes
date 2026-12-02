from __future__ import annotations

import math

from examples.random_motorbasic import RandomMotorBasicController
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cube import Cube
    from runner import ToioRunner


class ToioGui:
    def __init__(self, runner: "ToioRunner") -> None:
        try:
            import tkinter as tk
        except ImportError as exc:  # pragma: no cover - depends on local Python build
            raise RuntimeError("Tkinter is required to use the toio GUI.") from exc

        self.tk = tk
        self.runner = runner
        self.app = runner.app
        self.frame_interval_ms = max(1, int(1000 / max(1, runner.framerate)))
        self.canvas_padding = 28
        self.sidebar_width = 260
        self._frame_job: str | None = None

        self.root = tk.Tk()
        self.root.title("toio_python")
        self.root.geometry("1080x760")
        self.root.minsize(920, 680)
        self.root.configure(bg="#e8e0d3")

        self.status_var = tk.StringVar(value="Start `rust_osc`, then place a cube on the mat.")

        self._build_layout()
        self._bind_events()

    def run(self) -> None:
        self.runner.start()
        self._draw()
        self._schedule_frame()

        try:
            self.root.mainloop()
        finally:
            if self._frame_job is not None:
                try:
                    self.root.after_cancel(self._frame_job)
                except self.tk.TclError:
                    pass
            self.runner.stop()
            if self.root.winfo_exists():
                self.root.destroy()

    def _build_layout(self) -> None:
        tk = self.tk

        container = tk.Frame(self.root, bg="#e8e0d3")
        container.pack(fill="both", expand=True, padx=14, pady=14)

        canvas_frame = tk.Frame(container, bg="#f5f1e8", highlightbackground="#b8ab95", highlightthickness=1)
        canvas_frame.pack(side="left", fill="both", expand=True)

        self.canvas = tk.Canvas(
            canvas_frame,
            bg="#f5f1e8",
            highlightthickness=0,
            width=760,
            height=760,
        )
        self.canvas.pack(fill="both", expand=True)

        sidebar = tk.Frame(
            container,
            bg="#faf6ee",
            width=self.sidebar_width,
            highlightbackground="#b8ab95",
            highlightthickness=1,
        )
        sidebar.pack(side="right", fill="y", padx=(14, 0))
        sidebar.pack_propagate(False)

        title = tk.Label(
            sidebar,
            text="toio canvas",
            bg="#faf6ee",
            fg="#2c2418",
            font=("Helvetica", 18, "bold"),
        )
        title.pack(anchor="w", padx=16, pady=(16, 6))

        subtitle = tk.Label(
            sidebar,
            text="Click the mat to target cube 0.\nUse the buttons or keyboard shortcuts for the active controller.",
            justify="left",
            bg="#faf6ee",
            fg="#5c4d37",
            font=("Helvetica", 11),
        )
        subtitle.pack(anchor="w", padx=16, pady=(0, 14))

        buttons = tk.Frame(sidebar, bg="#faf6ee")
        buttons.pack(fill="x", padx=16)
        for index in range(1, 9):
            button = tk.Button(
                buttons,
                text=str(index),
                width=4,
                command=lambda value=str(index): self._run_key(value),
                bg="#efe4d2",
                fg="#2c2418",
                activebackground="#dcc7a8",
                relief="flat",
                font=("Helvetica", 11, "bold"),
            )
            button.grid(row=(index - 1) // 2, column=(index - 1) % 2, sticky="ew", padx=4, pady=4)
        buttons.grid_columnconfigure(0, weight=1)
        buttons.grid_columnconfigure(1, weight=1)

        tools = tk.Frame(sidebar, bg="#faf6ee")
        tools.pack(fill="x", padx=16, pady=(12, 0))

        tk.Button(
            tools,
            text="Random movement (no mat)",
            command=self._start_random_motorbasic,
            bg="#efe4d2",
            fg="#2c2418",
            activebackground="#dcc7a8",
            relief="flat",
            font=("Helvetica", 11, "bold"),
        ).pack(fill="x", pady=(0, 8))

        tk.Button(
            tools,
            text="Stop movement",
            command=self._stop_movement,
            bg="#e7c8c3",
            fg="#4d1f18",
            activebackground="#dba9a2",
            relief="flat",
            font=("Helvetica", 11, "bold"),
        ).pack(fill="x", pady=(0, 8))

        state_button = tk.Button(
            tools,
            text="Print State",
            command=self.app.print_active_cubes,
            bg="#d8e5da",
            fg="#1d3722",
            activebackground="#c2d8c4",
            relief="flat",
            font=("Helvetica", 11, "bold"),
        )
        state_button.pack(fill="x")

        quit_button = tk.Button(
            tools,
            text="Quit",
            command=self._request_close,
            bg="#e7c8c3",
            fg="#4d1f18",
            activebackground="#dba9a2",
            relief="flat",
            font=("Helvetica", 11, "bold"),
        )
        quit_button.pack(fill="x", pady=(8, 0))

        help_text = tk.Label(
            sidebar,
            text="Commands also work on stdin when you run with `--interactive`.\n\nEsc closes the window.",
            justify="left",
            wraplength=self.sidebar_width - 32,
            bg="#faf6ee",
            fg="#6e604b",
            font=("Helvetica", 10),
        )
        help_text.pack(anchor="w", padx=16, pady=(14, 10))

        status_label = tk.Label(
            sidebar,
            textvariable=self.status_var,
            justify="left",
            anchor="nw",
            wraplength=self.sidebar_width - 32,
            bg="#faf6ee",
            fg="#2c2418",
            font=("Courier", 10),
        )
        status_label.pack(fill="both", expand=True, padx=16, pady=(0, 16))

    def _bind_events(self) -> None:
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.root.bind("<KeyPress>", self._on_key_press)
        self.root.bind("<Escape>", lambda _event: self._request_close())
        self.root.protocol("WM_DELETE_WINDOW", self._request_close)
        self.canvas.focus_set()

    def _schedule_frame(self) -> None:
        self._frame_job = self.root.after(self.frame_interval_ms, self._frame)

    def _frame(self) -> None:
        if not self.app.running:
            self._frame_job = None
            self.root.quit()
            return

        self.runner.tick()
        self._draw()
        self._schedule_frame()

    def _draw(self) -> None:
        self.canvas.delete("all")

        width = max(1, self.canvas.winfo_width())
        height = max(1, self.canvas.winfo_height())
        layout = self._compute_layout(width, height)
        world_left, world_top, world_right, world_bottom = self._mat_bounds()

        self.canvas.create_rectangle(0, 0, width, height, fill="#f0eadf", outline="")

        grid_step = (world_right - world_left) / 4.0
        for index in range(5):
            gx = world_left + (grid_step * index)
            gy = world_top + (grid_step * index)
            x0, y0 = self._world_to_canvas(gx, world_top, layout)
            x1, y1 = self._world_to_canvas(gx, world_bottom, layout)
            self.canvas.create_line(x0, y0, x1, y1, fill="#dccfb9", width=1)
            x0, y0 = self._world_to_canvas(world_left, gy, layout)
            x1, y1 = self._world_to_canvas(world_right, gy, layout)
            self.canvas.create_line(x0, y0, x1, y1, fill="#dccfb9", width=1)

        left, top = self._world_to_canvas(world_left, world_top, layout)
        right, bottom = self._world_to_canvas(world_right, world_bottom, layout)
        self.canvas.create_rectangle(left, top, right, bottom, fill="#fffdf8", outline="#8c7a5f", width=2)

        self.canvas.create_text(
            left,
            top - 10,
            anchor="sw",
            text="Processing-style mat view",
            fill="#5c4d37",
            font=("Helvetica", 11, "bold"),
        )

        active_cubes = [cube for cube in self.app.cubes if cube.is_active]
        for cube in active_cubes:
            self._draw_cube(cube, layout)

        if not active_cubes:
            self.canvas.create_text(
                width / 2,
                height / 2,
                text=("No mat position available" if isinstance(self.runner.controller, RandomMotorBasicController)
                      else "Waiting for cube position updates"),
                fill="#8c7a5f",
                font=("Helvetica", 18, "bold"),
            )

        self.status_var.set(self._status_text(active_cubes))

    def _draw_cube(self, cube: "Cube", layout: tuple[float, float, float]) -> None:
        cx, cy = self._world_to_canvas(cube.x + self.app.x_offset, cube.y + self.app.y_offset, layout)
        size = max(14.0, layout[2] * 20.0)
        angle = math.radians(cube.theta)
        corners = [(-size / 2, -size / 2), (size / 2, -size / 2), (size / 2, size / 2), (-size / 2, size / 2)]

        points: list[float] = []
        for px, py in corners:
            rx = (px * math.cos(angle)) - (py * math.sin(angle))
            ry = (px * math.sin(angle)) + (py * math.cos(angle))
            points.extend([cx + rx, cy + ry])

        self.canvas.create_polygon(points, fill="#1f1f1f", outline="#f7f2e8", width=2)

        heading_x = cx + (math.cos(angle) * size * 0.95)
        heading_y = cy + (math.sin(angle) * size * 0.95)
        self.canvas.create_line(cx, cy, heading_x, heading_y, fill="#e8a45b", width=3)

        if cube.target_x or cube.target_y:
            tx, ty = self._world_to_canvas(cube.target_x + self.app.x_offset, cube.target_y + self.app.y_offset, layout)
            self.canvas.create_oval(tx - 5, ty - 5, tx + 5, ty + 5, outline="#b94f43", width=2)
            self.canvas.create_line(tx - 9, ty, tx + 9, ty, fill="#b94f43", width=2)
            self.canvas.create_line(tx, ty - 9, tx, ty + 9, fill="#b94f43", width=2)

        label = f"{cube.id}  {cube.x}, {cube.y}  {cube.theta}°"
        self.canvas.create_text(
            cx,
            cy - size - 12,
            text=label,
            fill="#2c2418",
            font=("Helvetica", 10, "bold"),
        )

    def _mat_bounds(self) -> tuple[float, float, float, float]:
        left = self.app.mat_dimension[0] - self.app.x_offset
        top = self.app.mat_dimension[1] - self.app.y_offset
        right = left + (self.app.mat_dimension[2] - self.app.mat_dimension[0])
        bottom = top + (self.app.mat_dimension[3] - self.app.mat_dimension[1])
        return float(left), float(top), float(right), float(bottom)

    def _compute_layout(self, width: int, height: int) -> tuple[float, float, float]:
        world_limit = max(self.app.mat_dimension[2], self.app.mat_dimension[3]) + 45
        usable_width = max(1, width - (self.canvas_padding * 2))
        usable_height = max(1, height - (self.canvas_padding * 2))
        scale = min(usable_width / world_limit, usable_height / world_limit)
        offset_x = (width - (world_limit * scale)) / 2.0
        offset_y = (height - (world_limit * scale)) / 2.0
        return offset_x, offset_y, scale

    def _world_to_canvas(self, x: float, y: float, layout: tuple[float, float, float]) -> tuple[float, float]:
        offset_x, offset_y, scale = layout
        return offset_x + (x * scale), offset_y + (y * scale)

    def _canvas_to_world(self, x: float, y: float, layout: tuple[float, float, float]) -> tuple[int, int]:
        offset_x, offset_y, scale = layout
        world_x = int(round((x - offset_x) / scale))
        world_y = int(round((y - offset_y) / scale))
        return world_x, world_y

    def _status_text(self, active_cubes: list["Cube"]) -> str:
        if isinstance(self.runner.controller, RandomMotorBasicController):
            state = "Running" if self.runner.controller.moving else "Stopped"
            return (f"Random movement: {state}\n"
                    f"Cube IDs: {', '.join(str(c.id) for c in self.app.cubes)}\n\n"
                    "No mat required.\n2: Start  3/4: Stop\n\n"
                    "Uses wheel speeds only; no boundary or collision avoidance.")
        if not active_cubes:
            return "No active cubes\n\n1. Start `rust_osc`\n2. Place the cube on the mat\n3. Use the current controller shortcuts"

        lines = []
        for cube in active_cubes:
            lines.append(
                f"cube {cube.id}\n"
                f"  pos: {cube.x}, {cube.y}\n"
                f"  theta: {cube.theta}\n"
                f"  batt: {cube.battery}\n"
                f"  ready: {cube.ready}"
            )
        return "\n\n".join(lines)

    def _start_random_motorbasic(self) -> None:
        if not isinstance(self.runner.controller, RandomMotorBasicController):
            self._stop_movement()
            self.runner.controller = RandomMotorBasicController(self.app)
        self.runner.controller.start_random_move()
        self.canvas.focus_set()

    def _stop_movement(self) -> None:
        self.runner.controller.on_stop()
        for cube in self.app.cubes:
            self.app.motor_basic(cube.id, 0, 0)
        self.canvas.focus_set()

    def _run_key(self, key: str) -> None:
        self.runner.handle_key(key)
        self.canvas.focus_set()

    def _on_key_press(self, event: Any) -> None:
        key = (event.char or "").strip()
        if key in {str(index) for index in range(1, 9)}:
            self.runner.handle_key(key)

    def _on_canvas_click(self, event: Any) -> None:
        layout = self._compute_layout(max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height()))
        world_x, world_y = self._canvas_to_world(event.x, event.y, layout)
        self.runner.mouse_pressed(world_x, world_y)
        self.canvas.focus_set()

    def _on_canvas_release(self, _event: Any) -> None:
        self.runner.mouse_released()

    def _request_close(self) -> None:
        self.runner.request_stop()
        self.root.quit()
