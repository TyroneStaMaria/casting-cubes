# Select and move a group of cubes

The app uses two gestures. The first selects cubes inside a freehand lasso. The second moves the selected group across the mat.

The prototype already maps the index fingertip to mat coordinates. Each cube reports its own position on the mat. These two inputs let the app identify the cubes inside the lasso even when the hand covers a cube in the camera image. For camera setup, see the [calibration guide](CALIBRATION.md).

## Gesture controls

1. **Select the group.** Pinch your thumb and index finger together. Hold the pinch and trace around the cubes. The screen shows the lasso and a line from your fingertip back to the start. Release to select each cube whose center is inside the lasso or on its edge. The selected cubes light up and stay in place.
2. **Move the group.** Pinch again and drag in the desired direction. The screen shows a target for each selected cube. Each target is the cube’s starting position plus the same drag distance and direction. This keeps the spacing between the target positions. Release the pinch to send the targets through the existing [cube controls](../robot/toio_python/cube.py).

If any target falls outside the usable mat area, highlight it and let the user try the move again. If hand tracking stops during a drag, cancel that drag. A lost hand must never count as a release.

## First demonstration

Place three cubes on the mat. Select two of them. Confirm that only those two light up. Then drag the pair a short distance along a clear path. The demonstration is complete when both selected cubes reach their displayed targets and the third cube stays in place.

## Run with the saved calibration

Start the Rust OSC bridge. Close the Python cube display so the gesture app can use port 3333. Close the calibration window to release the camera. From the repository root, run:

```sh
gesture_detection/.venv/bin/python -m pip install -r gesture_detection/requirements.txt
gesture_detection/.venv/bin/python -m gesture_detection --select-and-move
```

Place the three cubes on the mat. Wait until the window shows three cube IDs. Show an open hand before the first pinch. Keep your index fingertip close to the mat while you drag. A blue cross shows each target. A red cross marks a target outside the saved mat bounds. Release to cancel an invalid move, then try again. Press **R** to clear the selection and turn off its lights.
