# Bring-up: PC first, Raspberry Pi second

## 1. Install server dependencies

From repository root (Python 3.11+):

```bash
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# Linux: source .venv/bin/activate
python -m pip install -r server_python/requirements.txt pytest
python -m pytest -q tests
```

Install a local Mosquitto broker. For temporary loopback-only development, use a controlled local Mosquitto configuration. For network use, configure password/ACL as in `deploy/` and use `.env` credentials. For Raspberry Pi systemd deployment create `/var/lib/magic-chess` writable by the `magicchess` service account and store `/etc/magic-chess.env` mode 600. Start and test Mosquitto before the Python service. Do not commit your `.env` or `secrets.h`.

## 2. Configure and start the Raspberry/PC server

Copy `.env.example` to `.env` and set the actual broker host, password, board ID and mode. For quick development in Windows/VS Code or Linux, use `python -m scripts.run_server` from the repository root; it loads `.env` without printing credentials. For systemd deployment, export variables with `EnvironmentFile`.

Cross-platform VS Code terminal:

```bash
python -m scripts.run_server
```

On a production Pi, use the systemd service in `deploy/` with protected environment credentials.

Set a long random `MAGIC_ADMIN_TOKEN` (not the example placeholder). In Windows PowerShell, you can generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Paste the resulting value into `.env` (without surrounding quotes) and **restart** `python -m scripts.run_server` whenever you edit `.env`.

Open the deployed UI at `https://magicchess-joel.duckdns.org`, paste the **exact value after `MAGIC_ADMIN_TOKEN=`** into the password field, and click **Actualizar estado**. The first page load intentionally makes no authenticated request. The token is required, not optional, and is never printed by the server. If you see `Invalid admin token`, check that you entered the admin token (not the MQTT password) and that the server was restarted after changing `.env`.

For the Azure MQTT broker, configure `MAGIC_MQTT_HOST=158.158.16.159`, `MAGIC_MQTT_PORT=8883`, and `MAGIC_MQTT_TLS=1`, and provide the broker credentials in `.env`. The CA certificate is `certs/ca.crt`; use it when configuring a client that accepts an explicit CA file. In PowerShell, `Test-NetConnection 158.158.16.159 -Port 8883` checks the TCP listener, not MQTT credentials or TLS validation.

The UI shows the official position and allows an explicit move confirmation or recovery after a board mismatch. The Azure deployment serves it over HTTPS at `https://magicchess-joel.duckdns.org`.

## 3. ESP32 firmware

1. Install VS Code + PlatformIO.
2. Open `firmware_esp32/`.
3. Copy `include/secrets.example.h` to `include/secrets.h` and set private Wi-Fi/broker credentials.
4. Choose **your actual ESP32 board** in `platformio.ini`.
5. Compile default firmware. Sensors and motors are disabled deliberately until wiring/calibration is verified.
6. Follow `docs/hardware.md` before setting `MAGIC_ENABLE_HALL=1` and eventually `MAGIC_ENABLE_MOTORS=1` in `config.h`.
7. `BOARD_ID` in `config.h` must equal `MAGIC_BOARD_ID` used by Python.

## 4. Local game workflow

Start with physical pieces at the usual starting position. The ESP32 publishes the observed 64 occupancy states. Use **Homing** from the UI only after validating the real endstop wiring; this is separate from playing chess. Make a legal move, then press the optional confirm button or click **Confirmar jugada física** in the web UI. If the resulting occupancy matches multiple legal moves (common for promotions), enter the desired UCI move (e.g., `a7a8n`) and confirm. Python updates the official board and stores game history. Remote/engine promotions pause until the user physically swaps the pawn and confirms the piece type; Hall presence alone is insufficient.

Before accepting moves from engines or opponents, the system requires sensor synchronization and a homed, calibrated actuator system. Sensor-simulated defaults will **not** report successful hardware motion.

## 5. External PC engine (optional)

On Pi set `MAGIC_MODE=engine` and `MAGIC_USE_PC_ENGINE=1`. The PC needs its own MQTT read/write ACL for the engine topics; run:

```bash
python -m scripts.run_engine
```

A PC with the same `MAGIC_BOARD_ID`, broker connection and `MAGIC_ENGINE_STRATEGY=alphabeta` or `grasp` will respond to requests. The included engine is an educational baseline, **not a fully optimized metaheuristic chess engine**. If the PC is offline or its request times out, the Raspberry automatically falls back to the local engine; setting `MAGIC_USE_PC_ENGINE=0` selects that engine immediately.

## 6. Remote board game (experimental)

Give each board a unique ID and opposite `MAGIC_BOARD_COLOR`. Configure matching `MAGIC_GAME_ID`, `MAGIC_REMOTE_PEER_ID` (the other board), `MAGIC_MODE=remote` and a mutually accessible MQTT broker with TLS and restrictive account permissions. Each Pi keeps local motor/sensor topics private and only publishes v2.0 movements to the remote broker. Remote broker/game authorization, handshake and durable reconnect behavior require integration testing before production use.

## 7. Lichess (experimental)

Set `MAGIC_MODE=lichess`, `MAGIC_LICHESS_GAME_ID`, and a **private** `MAGIC_LICHESS_TOKEN` with `board:play`. Uses the official Board API rather than browser automation. This initial adapter can stream an existing standard game and submit moves, but currently assumes the physical board starts synchronized to the official game; reconnect/replay/clock workflow needs end-to-end testing on an actual authorized account. No external engine suggestions may be used to assist human Lichess games.

## 8. Software-only end-to-end test (no ESP32 connected)

This is the recommended **next step** after the admin-token check. Keep `MAGIC_MODE=local` and the Mosquitto broker running. Do not run these commands while a real ESP32 is using the same topics: this simulator impersonates sensor measurements, not physical motion.

In terminal A start the server from the repository root:

```powershell
python -m scripts.run_server
```

In terminal B publish the currently saved official position:

```powershell
python -m scripts.simulate_sensors --software-only
```

On `https://magicchess-joel.duckdns.org`, provide the admin token from `.env` and click **Actualizar estado**. The JSON should show `sensor_connected: true` and `physical_sync: true` when the saved board position matches the simulated snapshot. To test the complete reconstruction of a human move, execute:

```powershell
python -m scripts.simulate_sensors --software-only --move e2e4
```

Then click **Confirmar jugada física** in the web UI. The response should be `status: accepted`, `uci: e2e4`; **Actualizar estado** should show a `moves` list containing `e2e4`. The simulator itself never publishes a motor command. These steps validate only the **software protocol**, not the real sensors or actuators.

If an old persisted game already contains moves, use a legal move for the position in the UI instead of assuming `e2e4` is legal. Never delete a saved game or reset a physical board without first reconciling its actual pieces.
