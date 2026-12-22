# Klipper transport used by Vision
These are the calibrated motion components from Magic-Chess
`feat/nrf52840-serial-hmi` at commit `42022ec6a075dc16a226403068ca0bb19660bc69`.
The planner and motion routines are kept intact; only the driver's Settings
import and the config reader were adapted to this package. This isolates the
existing Marlin option and standalone server_python from the new Vision mode.
When the physical calibration/controller changes upstream, review/sync these
modules and their integration tests together. Do not copy the default geometry
onto a different physical machine. The local calibration file is authoritative.
