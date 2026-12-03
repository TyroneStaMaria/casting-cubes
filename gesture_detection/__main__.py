import argparse


def main():
    parser = argparse.ArgumentParser(description="Calibrate the toio mat or track an index fingertip.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--cursor", action="store_true",
                        help="track an index fingertip with the saved calibration")
    modes.add_argument("--select-and-move", action="store_true",
                       help="select and move cubes with pinch gestures")
    args = parser.parse_args()
    if args.cursor or args.select_and_move:
        try:
            from .interaction.live_tracking import run_tracking
        except ModuleNotFoundError as error:
            if error.name != "mediapipe":
                raise
            parser.error("Install gesture_detection/requirements.txt to use live cursor mode.")
        run_tracking(select_and_move=args.select_and_move)
    else:
        from .ui.calibration_window import main as run_calibration

        run_calibration()

if __name__ == "__main__":
    main()
