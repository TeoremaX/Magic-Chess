# Architecture decision record — Magic Chess

## Roles

- **ESP32:** samples 64 Hall sensors through 8 SN74HC165N, debounces, reports full occupancy; drives XY steppers and servo from calibrated physical commands. No chess rules, FEN, Lichess or engine code.
- **Raspberry Pi:** authoritative `python-chess` game state, MQTT broker, HTTP UI, movement planning, persistence, and online adapters. Runs without a conventional PC.
- **Optional PC:** receives FEN and constraints via MQTT, computes a candidate legal move, returns UCI. Has no permission to send motor commands.
- **External board:** can have any hardware; implements agreed v2 movement JSON and game transport rules.

## Data paths

1. Hall sensors → ESP32 → local MQTT `magic/<board>/sensors` → Pi.
2. Human confirms final physical position (button or HTTP) → Pi searches all legal successor occupancies → commits only if one uniquely determined, or asks for explicit UCI.
3. Opponent move from Lichess/remote/engine → Pi validates legality, checks expected physical occupancy, plans transfers, sends command `magic/<board>/motor/command`.
4. ESP32 acknowledges, executes one transfer at a time, reports status; Pi waits for stable Hall snapshot matching expected occupancy before committing.
5. Optional PC engine communicates only via `magic/<board>/engine/{request,response}`.

### State and recoverability

- MQTT QoS 1 is requested for Python publications; PubSubClient on ESP32 publishes QoS 0. Both transports can lose or duplicate messages. Each motor command has a command ID and ESP32 caches the last 8 completed IDs during one boot.
- A command is **not** replayed blindly following a Pi or ESP32 reboot. Persisted `motion_in_flight` blocks further control until manual inspection.
- Hardware must match the chess position before external movement. Ambiguous capture, incomplete dragging, promotion require confirmation.
- Only standard chess; Chess960 requires a separate castling mapping and tests.
- Remote/Lichess orchestration is a first integration scaffold, not a certified fully recovered tournament session. Before unattended online games implement handshake, bidirectional move acknowledgements and resynchronization against the external authority (remote topic sequences are already persisted).
- The Azure CloudHub persists tournaments alongside its existing users, games and sessions in `cloud_server_state.json`; knockout brackets advance only after decisive results, while round-robin schedules are launched one round at a time. Game clocks are decremented by the cloud server and their remaining times are returned with game details.

## Non-goals and constraints

- No internet is needed for local play (Pi may also host a private hotspot). Lichess and a remote broker require internet.
- No hardcoded credentials. Keep `secrets.h` and `.env` private. Do not expose port 1883 or the HTTP API directly to the internet.
- In the Azure deployment, Caddy terminates HTTPS on port `443` (`https://magicchess-joel.duckdns.org`) and proxies to `127.0.0.1:8000`, while Mosquitto serves MQTT over TLS on port `8883` (`158.158.16.159`) with `ca.crt`, user credentials, and ACLs.
- `MAX_WAYPOINTS`, magnetic coupling, servo angles, mechanical reach and actual path clearance need bench verification before enabling motor output.
