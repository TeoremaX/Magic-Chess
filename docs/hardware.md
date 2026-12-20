# Hardware commissioning — do not skip

**Hardware is disabled by default.** Both `MAGIC_ENABLE_HALL` and `MAGIC_ENABLE_MOTORS` are `0` in `firmware_esp32/include/config.h`. With default config there is deliberately *no real sensor reading and no physical movement*.

## Confirm the controller and wiring

1. Identify the exact ESP32 model (classic ESP32, C6, etc.) and set the correct PlatformIO board. The included `esp32dev` is only a generic starting target.
2. Configure all GPIO values in `config.h`: SN74HC165N `LOAD`, `CLOCK`, serial `DATA`, dual A4988 `STEP`, `DIR`, `ENABLE`, each endstop and the servo, plus optional confirmation button. Ensure GPIOs are available, have correct boot behavior and share an appropriate ground.
3. Verify each A3144 supply and logic voltage. Common A3144 parts use a supply above 3.3 V and an open-collector output; pull the output up to **3.3 V** for the SN74HC165N/ESP32 logic where electrically appropriate. Never feed 5 V directly into a 3.3 V input. Validate component variants with their datasheets.
4. Verify the cascaded 165 serial order by moving one test magnet across each of the 64 sensors, then update `SENSOR_INDEX_TO_SQUARE`. Map index `0=a1`, `7=h1`, `56=a8`, `63=h8`. Validate debounce thresholds.
5. Power NEMA 17 steppers from appropriately sized separate motor supplies through A4988 drivers; set driver current limit, cooling, common ground and bulk decoupling as prescribed by the driver documentation. Servo SG90 should have adequate external supply.
6. Validate the home switch polarity, physical travel limits and mechanical hard stops **without pieces**. Add a physical power cut/emergency stop for actuators; the program alone is not a safety device.
7. Calibrate `STEPS_PER_FILE`, `STEPS_PER_RANK`, origin, min/max travel, XY directions and magnet servo positions. Verify that `x=0..7`,`y=0..7` are mechanically reachable.
8. Test a single transfer with very slow motor settings on an empty board. Check magnetic pickup/release and path clearance around adjacent pieces.
9. Offboard capture slot `x=8` is optional and requires a verified mechanical corridor and physical storage. Without it, the system rejects automatic captures; this is intentional.
10. When a remote/engine pawn promotes, the hardware currently cannot replace it with a new piece. Swap the pawn manually for the selected queen/rook/bishop/knight and press **Confirmar cambio de pieza coronada**. Hall sensors alone cannot validate that piece type.
11. For castling/knight routes, the center-to-center path planner may reject an otherwise legal chess move if pieces block all safe paths. Do not disable the collision check to get motion.

**Remaining commissioning gaps:** no motor calibration data or hardware-specific pinout were supplied. A true full board motion test is therefore impossible until those values and the geometry of the magnet mechanism are established.

## Artillery Sidewinder X2 fork calibration

The fork geometry and board placement are provisional. Keep `MAGIC_MOTION_CALIBRATED=0` while measuring or changing any setting. The `.env` parameters cover the playable-grid origin and cell size, physical board border, safe X/Y/Z limits, tool offsets, graveyard shape/side/spacing, fork approach/release distances, and Z heights. The graveyard row Y positions are derived from the playable-board origin, eight cell widths, the selected side's border, first-row gap, and row spacing. Its shape may change as long as it remains 24 slots for the current inventory model.

Z grab height defaults to `MAGIC_BOARD_SURFACE_Z_MM + MAGIC_NECK_ENGAGE_HEIGHT_MM`; an explicit `MAGIC_Z_GRAB_HEIGHT` overrides that sum. The driver adds `MAGIC_TOOL_OFFSET_Z_MM` to the effective target when generating printer Z moves. The reported 114 mm board surface, 9 mm neck height, and 33 mm fork offset are unverified estimates, not active calibration values.

Calibrate in order, and stop after any unexpected contact or coordinate mismatch:

1. **Read only:** run `python scripts/test_horquilla.py --check`. Do not infer the physical frame from coordinates unless the axes were deliberately initialized and verified.
2. **Measure the layout:** with the printer stationary, measure the playable `a1` origin, `h8` center, cell width, board borders, safe reachable limits with the fork installed, cemetery slot centers, board-surface height, neck engagement height, and nozzle-to-fork Z offset. Update the matching `MAGIC_*` settings; do not enable motion.
3. **Dry-run:** inspect `python scripts/test_horquilla.py --table` and the dry-run output for a single proposed transfer. Confirm every coordinate against the physical measurements and configured limits.
4. **Establish coordinates deliberately:** never run `G28 X` with this fork. Only initialize coordinates after manually verifying the carriage position and a clear path; `SET_KINEMATIC_POSITION` changes Klipper's coordinate frame but does not move the motors.
5. **Clearance checks:** with no pieces in the path and the emergency stop available, verify Z clearance first, in small increments. Then test X and Y separately at a height clear of the board and box. Do not combine exploratory moves.
6. **Single-piece test:** stop the game server and use one sacrificial piece. Only after stages 1–5 have been verified, temporarily set `MAGIC_MOTION_CALIBRATED=1` for the supervised script test. Run with `--send --step`, verify approach, neck engagement, lift, release, and retreat separately, and stop on any unexpected contact. Return the flag to `0` after the test or before changing any geometry.
7. **Enable normal motion only after sign-off:** leave `MAGIC_MOTION_CALIBRATED=0` by default. Set it to `1` only after the staged test succeeds and the measurements are confirmed; return it to `0` whenever geometry changes.

Movement actions in the test script require `--send`, `--step`, `MAGIC_MOTION_CALIBRATED=1`, a ready Klipper state, initialized XYZ, and interactive confirmation. `--set-pos --send` only changes the coordinate frame, but can make later motion dangerous if the manually measured position is wrong. These checks reduce risk; they cannot eliminate the need for direct supervision.
