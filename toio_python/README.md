# toio_python

A standalone Python port of the `toio_processing` sketch.

## What it does
- Receives cube updates over OSC on `3333`
- Sends motor, light, sound, and sensor requests over OSC to `3334`
- Keeps `toio_processing_app.py` focused on the Rust OSC bridge and cube state
- Moves loop control, stdin commands, keybinds, and GUI interaction into separate controller and runner modules

## Run
1. Install dependencies:
```bash
python3 -m pip install -r requirements.txt
```
2. Start the OSC bridge in `rust_osc`.
3. Run the Python app from this folder:
```bash
cd toio_python
python3 main.py --gui --print-state
# example: start random movement immediately
python3 main.py --controller random-movement --startup-key 2
```

You can also run it as a package:
```bash
python3 -m toio_python --gui --print-state
```

Optional flags:
- `--controller`: choose `demo`, `control-bots`, `random-movement`, or `random-motorbasic`
- `--startup-key`: run one controller key action automatically at startup
- `--interactive`: also accept stdin commands in the terminal
- `--gui`: open the Processing-style canvas window
- `--print-state`: print active cube state on an interval
- `--windows-mode`: wait for cubes to report active before starting the controller

## Interactive commands
- `1` through `8`: forwarded to the active controller
- `--startup-key N`: runs the same controller action once at startup without pressing a key
- `click X Y`: send the click to the active controller
- `state`: print the current active cube states
- `quit`: stop the app

## Module layout
- `toio_processing_app.py`: OSC transport, cube state, and Rust bridge event decoding
- `controller.py`: input handlers and controller behavior
- `runner.py`: app loop, stdin handling, and periodic state logging
- `gui.py`: Tk GUI wired to the runner instead of directly to the OSC app

## Using it as a module
```python
from toio_python import DemoController, ToioProcessingApp, ToioRunner

app = ToioProcessingApp(n_cubes=2)
runner = ToioRunner(app, DemoController(app))
runner.start()
app.cubes[0].target(200, 200, 270)
runner.stop()
```

## Random movement without a mat

In the GUI, click **Random movement (no mat)** to switch to random wheel
control using `/motorbasic`. Click **Stop movement** to stop, or close the
window. The existing mat-based random controller remains available.

This mode commands all configured cube IDs, including cubes with no position
updates. Set `--cubes` to the number connected to the Rust bridge; IDs follow
connection order. It changes wheel speeds every 0.4–1.2 seconds and does not
provide boundary or collision avoidance. The mat canvas cannot show their
positions without the mat.

You can also select this entry point directly:

```bash
python3 main.py --gui --controller random-motorbasic --cubes 1
# Press 2 to start, 3 or 4 to stop; add --startup-key 2 to start immediately.
```

Do not use `--windows-mode` for mat-free operation: it waits for position updates.
