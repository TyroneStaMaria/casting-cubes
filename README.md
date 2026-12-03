# toio swarm storytelling

Use a camera to select and move toio cubes on a mat. The Rust bridge connects to the cubes through Bluetooth. The Python apps use the bridge to read cube positions and send movement commands.

## Setup

Install Rust with Cargo and Python with Tk support. From the repository root, set up the two Python environments once.

```sh
python3 -m venv robot/toio_python/.venv-tk
robot/toio_python/.venv-tk/bin/python -m pip install -r robot/toio_python/requirements.txt

python3 -m venv gesture_detection/.venv
gesture_detection/.venv/bin/python -m pip install -r gesture_detection/requirements.txt
```

On the first tracking run, the app prints the download command if the hand model is missing.

## Launch

Run these commands from the repository root. Keep the phone camera and mat in the same position after calibration.

1. **Connect the cubes.** Turn them on and start the bridge in the first terminal. The bridge searches for nearby toio cubes and connects to them. Keep the bridge running.

   ```sh
   ./scripts/bridge.sh
   ```

   To connect only to specific registered cubes, use `./scripts/bridge.sh -a 1,2` with their IDs.

2. **Calibrate the camera.** For a new camera position, open the cube display in a second terminal and the calibration window in a third. Use the display to read the cube coordinates. Record four marks, review the mapping, and click **Save**. Close both windows when you finish. If you already have a calibration for this camera position, skip this step.

   ```sh
   ./scripts/cube-display.sh --cubes 2
   ```

   ```sh
   ./scripts/gestures.sh
   ```

3. **Select and move cubes.** Place the cubes on the mat and start gesture control. The cube display must be closed because both apps receive cube updates on port 3333.

   ```sh
   ./scripts/gestures.sh --select-and-move
   ```

To check the fingertip position with a saved calibration, run `./scripts/gestures.sh --cursor`. Cursor mode needs only the camera. Each script accepts `--help`.

## Guides

| Task | Guide |
| --- | --- |
| Connect the toio cubes with the Rust OSC bridge | [Robot setup](robot/README.md) |
| Register a cube ID | [Cube registration](robot/README_registering-toio-ids.md) |
| Monitor and control cubes with Python | [Python cube app](robot/toio_python/README.md) |
| Calibrate the camera or track a fingertip | [Camera calibration](gesture_detection/CALIBRATION.md) |
| Select and move cubes with gestures | [Gesture controls](gesture_detection/SELECT_AND_MOVE.md) |
