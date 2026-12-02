from __future__ import annotations

import argparse

from controller import DemoController
from examples.control_bots import ControlBotsController
from examples.random_movement import RandomMovementController
from examples.random_motorbasic import RandomMotorBasicController
from gui import ToioGui
from runner import ToioRunner
from toio_processing_app import ToioProcessingApp


CONTROLLERS = {
    "demo": DemoController,
    "control-bots": ControlBotsController,
    "random-movement": RandomMovementController,
    "random-motorbasic": RandomMotorBasicController,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Standalone Python port of the toio Processing sketch.")
    parser.add_argument("--controller", choices=sorted(CONTROLLERS), default="demo", help="Controller to attach to the OSC app")
    parser.add_argument("--startup-key", choices=[str(index) for index in range(1, 9)], help="Run one controller key action automatically at startup")
    parser.add_argument("--cubes", type=int, default=3, help="Number of cubes to track")
    parser.add_argument("--framerate", type=int, default=30, help="Main loop frame rate")
    parser.add_argument("--listen-host", default="0.0.0.0", help="Host for incoming OSC")
    parser.add_argument("--listen-port", type=int, default=3333, help="Port for incoming OSC")
    parser.add_argument("--send-host", default="127.0.0.1", help="Host for outgoing OSC")
    parser.add_argument("--send-port", type=int, default=3334, help="Port for outgoing OSC")
    parser.add_argument("--interactive", action="store_true", help="Read commands from stdin")
    parser.add_argument("--gui", action="store_true", help="Open a Processing-style control window")
    parser.add_argument("--print-state", action="store_true", help="Print active cube state on an interval")
    parser.add_argument("--windows-mode", action="store_true", help="Wait for cubes to report active before running")
    return parser


def build_runner(args: argparse.Namespace) -> ToioRunner:
    app = ToioProcessingApp(
        n_cubes=args.cubes,
        listen_host=args.listen_host,
        listen_port=args.listen_port,
        send_host=args.send_host,
        send_port=args.send_port,
    )
    controller = CONTROLLERS[args.controller](app)
    return ToioRunner(
        app,
        controller,
        framerate=args.framerate,
        print_state=args.print_state,
        interactive=args.interactive,
        wait_for_connections=args.windows_mode,
        startup_key=args.startup_key,
    )


def main() -> None:
    args = build_parser().parse_args()
    runner = build_runner(args)
    if args.gui:
        ToioGui(runner).run()
    else:
        runner.run()


if __name__ == "__main__":
    main()
