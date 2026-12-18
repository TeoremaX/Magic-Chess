# Magic Chess ♟️ — standalone modular smart chess board

A modular chess-board prototype: **ESP32 controls real-time hardware; Raspberry Pi owns chess rules, MQTT and games; a PC can optionally run heavy AI/metaheuristics.** Interoperability uses the supplied MQTT JSON v2.0 movement format independently of hardware.

## Choose your client

- **Teo — PC vision + BLE:** [vision_client/README.md](vision_client/README.md) (camera, local Stockfish, Azure MQTT TLS, Lichess, promotion, circular display, encoder, buzzer, settings and analysis). Install entirely from this checkout; no dependency on the old local project. [TinyML voice dataset and firmware](vision_client/edge_voice/README.md).
- **Joel — physical controller / HMI:** the existing firmware, Raspberry Pi/client and cloud server directories described below. Azure remains the shared game authority for both clients.

The clients are alternatives for the same board ID. Do not run both game clients simultaneously with identical credentials; each teammate uses their own board ID. Motors and Hall sensors are not activated by the vision client. Voice data and private credentials must remain outside Git.

## Project structure

```text
firmware_esp32/       PlatformIO C++: Hall shift-register scan, motors, servo, MQTT
server_python/        python-chess session, motor orchestration, HTTP, MQTT, Lichess/remote
engine_core/          Portable local/PC chess search (alpha-beta + research GRASP RCL)
engine_worker/        Optional MQTT worker that can run on a separate PC
scripts/              VS Code entry points loading .env for server/PC engine
tests/                Pure path planner and chess-protocol/session tests
docs/                 MQTT v2.0 PDF, architecture, hardware and bring-up guides
deploy/               Raspberry Pi systemd and Mosquitto configuration templates
```

**Start here:** [docs/quickstart.md](docs/quickstart.md), then [docs/hardware.md](docs/hardware.md).

## Fixed architectural rules

1. The ESP32 has **no** chess, Lichess or other-board rules.
2. The Pi keeps the official state using `python-chess`, and continues local games without the PC or internet.
3. A PC is a replaceable MQTT computational worker, never a motor controller.
4. The **move** contract is the supplied [JSON MQTT v2.0 PDF](docs/esquema_mqtt_v2.pdf). Internal physical messages are deliberately separate. External game framing is specified in [docs/protocol.md](docs/protocol.md).

## Safety and current limits

This is **a codebase ready for bench integration, not a proven automatic mechanism**. ESP32 hardware features are off until correct GPIO, shift-register bit mapping, motor calibration, magnetic geometry, power/limits and emergency stop are verified. A conservative planner may decline legal chess moves whose physical path cannot be shown collision-free. Promotion requires manual piece replacement and explicit confirmation; the A3144 sensors cannot distinguish piece types. The remote-board and Lichess adapters require real peer/token end-to-end integration and recovery tests. The PDF provides examples, **not** a complete executable JSON Schema.

The engine is a working educational alpha-beta implementation with an experimental GRASP-inspired root restricted candidate list, **not** a finished research-grade GRASP+VND motor. Tournament-grade fairness, robust distributed reconciliation and unattended game operation are outside this initial hardware-safe release.

## Tests

```bash
python -m pip install -r server_python/requirements.txt pytest
python -m pytest -q tests
python -m compileall -q server_python engine_core engine_worker
```

A GitHub Actions workflow tests Python and compiles the default (hardware-disabled) firmware after the repository is made available.
