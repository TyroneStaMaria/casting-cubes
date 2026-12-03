# Agent Instructions

## Scope

- Keep the prototype simple and design it for one user.

## Code Review and Tests

- When asked to review code, check only for immediate errors, incorrect logic, and code defects in normal use.
- Skip extensive tests, unit tests, and checks for multiple edge cases unless the user asks for them.

## References

| Task | File |
| --- | --- |
| Set up and run the Rust OSC bridge | `robot/README.md` |
| Set up and run the Python app | `robot/toio_python/README.md` |
| Register toio IDs | `robot/README_registering-toio-ids.md` |
| Print ArUco markers, calibrate the camera with cube positions, or run the fingertip cursor | [Calibration guide](gesture_detection/CALIBRATION.md) |
| Implement gesture selection or group movement | [Select and move plan](gesture_detection/SELECT_AND_MOVE.md) |
