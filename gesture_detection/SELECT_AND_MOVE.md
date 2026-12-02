# Select and move a group of cubes

The planned interaction uses two gestures. The first selects cubes inside a rectangle. The second moves the selected group across the mat.

The prototype already maps the index fingertip to mat coordinates. Each cube reports its own position on the mat. These two inputs let the app identify the cubes inside the rectangle even when the hand covers a cube in the camera image. For camera setup, see the [calibration guide](CALIBRATION.md).

## Proposed interaction

1. **Select the group.** Pinch the thumb and index finger near one corner of the group. Hold the pinch and drag to the opposite corner. The screen shows the rectangle as it grows. Release the pinch to select each cube whose center is inside the rectangle. The selected cubes light up and stay in place.
2. **Move the group.** Pinch again and drag in the desired direction. The screen shows a target for each selected cube. Each target is the cube’s starting position plus the same drag distance and direction. This keeps the spacing between the target positions. Release the pinch to send the targets through the existing [cube controls](../toio_python/cube.py).

If any target falls outside the usable mat area, highlight it and let the user try the move again. If hand tracking stops during a drag, cancel that drag. A lost hand must never count as a release.

## First demonstration

Place three cubes on the mat. Select two of them. Confirm that only those two light up. Then drag the pair a short distance along a clear path. The demonstration is complete when both selected cubes reach their displayed targets and the third cube stays in place.
