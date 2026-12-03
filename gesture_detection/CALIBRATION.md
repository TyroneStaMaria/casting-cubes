# Calibrate the phone camera and run the fingertip cursor

Use the saved calibration when the phone, zoom, image orientation, mat and camera framing match the setup used to record it. For this setup, go directly to [Run the fingertip cursor](#run-the-fingertip-cursor). If the phone or mat moves relative to the other, record the four cube positions again.

## Start the calibration window

Run the commands from the repository root.

```sh
gesture_detection/.venv/bin/python -m gesture_detection
```

For a new environment on this Mac, use the Homebrew Python that includes Tk. The previous pyenv Python 3.11.13 installation failed to import `_tkinter`.

```sh
/opt/homebrew/opt/python@3.14/bin/python3.14 -m venv gesture_detection/.venv
gesture_detection/.venv/bin/python -m pip install -r gesture_detection/requirements.txt
```

## Calibrate with a cube

Mount the phone so the camera can see the mat. Select the phone camera and click **Connect**. This method uses one cube and four printed grid crossings on the mat.

Start the [Rust bridge](../robot/README.md) and the [Python cube display](../robot/toio_python/README.md). Keep the cube’s position readout visible beside the calibration window.

1. Click **Mark cube positions…**. Choose a printed grid crossing near the top-left corner of the area where the cubes will move. Center one cube over that crossing and read its X and Y in the cube display.
2. Lift the cube. Click the **same crossing** in the camera image. Enter the X and Y you just read and click **Keep mark**. The click records a point on the mat surface, even when the camera views the cube at an angle.
3. Repeat near the top right, bottom right and bottom left, in that order. Use the actual readings at each crossing. The four pairs can have different X and Y values. Click **Apply marks** after the fourth pair.
4. In **Review Warp**, click a point to pin its mapped toio coordinates. The **Mat Bounds (toio)** fields set the coordinate range shown in this view. With four digital marks, their measured coordinate pairs determine the mapping.
5. Click **Save**. The cursor reads the default file, `gesture_detection/calibration.json`. Use **Save As…** for a separate copy and **Load…** to reopen a saved setup in the calibration window.

The recorded center check gave camera coordinates **(249.7, 248.4)** and cube coordinates **(250, 252)**, about 3.6 toio units apart. This measurement applies to that location. The project proceeded to the fingertip cursor after this check.

## Optional ArUco marker setup

Use the markers if you want an initial outline for manual box calibration. Print the [60 mm marker sheet](../output/pdf/toio-aruco-60mm.pdf) on A4 paper at **Actual Size (100%)**. Check that one black square measures 60 mm. Cut along the dotted lines. A [50 mm sheet](../output/pdf/toio-aruco-50mm.pdf) is also available.

Place one marker outside each mat corner. Start with ID 0 at the top left and place IDs 1, 2 and 3 clockwise. Open **Optional: Manual Box & ArUco** and select **Detect ArUco markers**. Once all four IDs appear, click **Fit Box to Markers**. Adjust the outline and its coordinate bounds to match known points on the mat. Applying a marker fit replaces the four-point cube fit in the editor.

## Run the fingertip cursor

Close or disconnect the calibration camera, then run:

```sh
gesture_detection/.venv/bin/python -m gesture_detection --cursor
```

Show one hand and bring the index fingertip close to the mat surface. The window displays the fingertip in the original image and its mapped toio X and Y. When tracking is lost, the cursor clears. If the hand model is missing, run the download command printed by the app and start it again.

## Reuse the mapping in code

Load the local file with `Calibration.load(path)`. Pass image pixels at the saved frame size to `map_points`. The cursor scales its normalized fingertip position to that size before mapping. A change in crop or orientation requires a new calibration. See [calibration.py](vision/calibration.py) and [cursor.py](ui/cursor.py).

The loader accepts the original box-only format and the format with four measured coordinate pairs. Use the loader for both. The saved calibration and downloaded hand model are local files excluded from Git.


## Source files

| Task | Files |
| --- | --- |
| Change calibration controls | [Window actions](ui/calibration_window.py) and [widget layout](ui/calibration_layout.py) |
| Change how the user records cube marks | [Reference marks](ui/reference_marks.py) |
| Find cameras or open a camera | [Camera access](vision/camera.py) |
| Change hand detection | [Hand tracking](vision/hand_tracking.py) |
| Start a live tracking session | [Live tracking](interaction/live_tracking.py) |
| Change cube selection or movement | [Select and move](interaction/select_and_move.py) |
