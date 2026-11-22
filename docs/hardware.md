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
