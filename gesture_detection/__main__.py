import argparse


def main():
    parser = argparse.ArgumentParser(description="Calibrate the toio mat or track an index fingertip.")
    parser.add_argument("--cursor", action="store_true",
                        help="track an index fingertip with the saved calibration")
    args = parser.parse_args()
    if args.cursor:
        try:
            from .cursor import run_cursor
        except ModuleNotFoundError as error:
            if error.name != "mediapipe":
                raise
            parser.error("Install gesture_detection/requirements.txt to use live cursor mode.")
        run_cursor()
    else:
        from .app import main as run_calibration

        run_calibration()

if __name__ == "__main__":
    main()
