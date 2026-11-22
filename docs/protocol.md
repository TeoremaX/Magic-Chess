# Messaging contract

The original **v2.0 document** is `docs/esquema_mqtt_v2.pdf`. It is an *example-based PDF specification*, not a formal JSON Schema file. Its `event_type=move` messages contain `timestamp`, `board_id`, `atomic_actions.moves[]` (`from`, `to`), `atomic_actions.removals[]` (`at`) and `game_context` (`is_castling`, `is_en_passant`, `promoted_to`, `is_check`, `is_mate`). The service builds these from a legal move.

## Separation of interoperability and internal telemetry

| Topic | Payload and source | Recipient |
|---|---|---|
| `magic/board_01/sensors` | `occupancy` + `board_id` + `boot_id` + `sequence` + `occupied` list (ESP32) | Pi |
| `magic/board_01/button` | `confirm` (optional ESP32 button) | Pi |
| `magic/board_01/motor/command` | `motor_command` + command ID + `type=transfer`/`home` + `waypoints` | ESP32 |
| `magic/board_01/motor/status` | `motor_status` + command ID + `state=accepted/completed/error/rejected` | Pi |
| `magic/board_01/engine/request` | `engine_request`, `request_id`, `fen`, time budget, strategy | PC |
| `magic/board_01/engine/response` | `engine_response`, `request_id`, `uci` | Pi |
| `magic/v2/games/GAME/moves/BOARD/SEQ` | **Unmodified v2.0 move JSON** | Remote peer |

**Important:** `occupancy` and `motor_command` are internal, not valid `move` messages of v2.0; no ESP32-generated check/mate flags. Internal data never leaves the private local broker.

## Example of an internal motor command (not v2 JSON)

```json
{
  "event_type":"motor_command","board_id":"board_01",
  "command_id":"unique-command-id","type":"transfer",
  "waypoints":[{"x":4,"y":1},{"x":4,"y":2},{"x":4,"y":3}]
}
```

The ESP32 interprets `x`,`y` as physical cell coordinates only (0=a-file/1st rank). It does not decide whether a move is chess-legal.

## Required extensions before robust interop

The PDF does not prescribe move sequencing, games, peers, acknowledgements, reconnects or source-of-truth election. This implementation places game/board/sequence in the topic while leaving the v2 payload untouched. It provides **basic** monotonic sequence handling, but sequence counters are persisted across restarts, but peer authentication is at broker level only. Agree on handshake, sequence persistence, replays and authority with the other project before using remote matches that matter.
