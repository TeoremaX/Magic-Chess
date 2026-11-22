# Validation record for the generated prototype

## Checks performed in the creation environment

- Python syntax checked with `python -m compileall -q server_python engine_core engine_worker scripts tests`.
- The isolated planner, MQTT-engine correlation and `.env` loader tests passed using `pytest`.
- The attached MQTT v2.0 PDF was inspected and copied into `docs/esquema_mqtt_v2.pdf` without altering its documented movement payload shape.
- Git changes were committed locally in distinct architectural stages.

## Checks NOT performed (environment or hardware unavailable)

- `python-chess` and `paho-mqtt` were not installed and the package mirror was unreachable. Tests requiring these dependencies were skipped locally; **the full suite has not been verified**.
- PlatformIO toolchain, Arduino libraries and the exact ESP32 board were unavailable, so no firmware compile or flash has been verified locally. CI is configured for an initial safe-default build once the GitHub repository is accessible.
- No end-to-end Mosquitto, Lichess, external broker or real ESP32 sensor/motor integration test was performed.
- No GPIO pinout, Hall voltage level, calibrated XY geometry, capture holder, magnet travel or physical emergency stop was supplied. **Do not enable hardware movement before bench validation.**

The project is an integrated source prototype and engineering baseline, not a certified physical product.
