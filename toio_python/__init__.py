from __future__ import annotations

import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

import controller as _controller
import cube as _cube
import runner as _runner
import toio_processing_app as _toio_processing_app

sys.modules.setdefault(f"{__name__}.controller", _controller)
sys.modules.setdefault(f"{__name__}.cube", _cube)
sys.modules.setdefault(f"{__name__}.runner", _runner)
sys.modules.setdefault(f"{__name__}.toio_processing_app", _toio_processing_app)

DemoController = _controller.DemoController
ToioController = _controller.ToioController
Cube = _cube.Cube
ToioRunner = _runner.ToioRunner
ToioProcessingApp = _toio_processing_app.ToioProcessingApp

__all__ = ["Cube", "DemoController", "ToioController", "ToioProcessingApp", "ToioRunner"]
