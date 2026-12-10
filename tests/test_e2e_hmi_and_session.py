import io
import json
from unittest.mock import MagicMock, patch
import chess

from server_python.config import Settings
from server_python.occupancy import occupied_squares
from server_python.printer_driver import MarlinPrinter
from server_python.serial_hmi_bridge import SerialHMIBridge
from server_python.session_manager import GameSession


def test_black_board_rotation_plans_180_degree_coordinates(tmp_path):
    settings = Settings(
        board_id="board_test",
        remote_peer_id="peer_test",
        mode="remote",
        board_color="white",
        actuator_type="static_fork",
        printer_enabled=False,
        cell_size_mm=25.0,
        board_origin_x_mm=45.0,
        board_origin_y_mm=70.0,
        storage_file=str(tmp_path / "state.json"),
    )
    dispatched = []
    session = GameSession(settings, motor_publish=dispatched.append)
    session.receive_sensors({
        "event_type": "occupancy",
        "board_id": "board_test",
        "boot_id": "boot1",
        "sequence": 1,
        "occupied": sorted(occupied_squares(chess.Board())),
    })

    # Azure asigna Negras -> el tablero lógico se rota 180° en coordenadas físicas
    session.set_board_color("black")
    res = session.accept_external("e2e4", "azure_remote")

    assert res["status"] == "scheduled"
    assert len(dispatched) == 1
    wp_origin, wp_dest = dispatched[0]["waypoints"]
    # e2 (4,1) rotado 180° -> (3,6) => X=132.5 mm, Y=232.5 mm
    assert (wp_origin["x_mm"], wp_origin["y_mm"]) == (132.5, 232.5)
    # e4 (4,3) rotado 180° -> (3,4) => X=132.5 mm, Y=182.5 mm
    assert (wp_dest["x_mm"], wp_dest["y_mm"]) == (132.5, 182.5)


def test_static_fork_slide_sequence_gcode():
    settings = Settings(
        actuator_type="static_fork",
        fork_slide_x_mm=0.0,
        fork_slide_y_mm=9.0,
        tool_offset_x=0.0,
        tool_offset_y=-28.0,
        z_travel_safe=62.0,
        z_grab_height=24.5,
    )
    sent_gcode = []

    fake_serial = MagicMock()
    fake_serial.in_waiting = 0
    fake_serial.is_open = True
    fake_serial.readline.return_value = b"ok\n"

    def capture_write(data: bytes):
        sent_gcode.append(data.decode("utf-8").strip())

    fake_serial.write.side_effect = capture_write

    with patch("server_python.printer_driver.serial.Serial", return_value=fake_serial):
        printer = MarlinPrinter(settings)
        printer.execute_transfer(
            [{"x_mm": 132.5, "y_mm": 232.5}, {"x_mm": 132.5, "y_mm": 182.5}],
            park_after=False,
        )

    # Verifica aproximación desplazada (-9 mm en Y -> Y_bed = 223.5 + 28 = 251.5) antes de abrazar en Y_bed = 260.5
    xy_moves = [cmd for cmd in sent_gcode if cmd.startswith("G1 X")]
    assert xy_moves[0].startswith("G1 X132.50 Y251.50")
    assert xy_moves[1].startswith("G1 X132.50 Y260.50")


def test_serial_hmi_bridge_sends_newline_json():
    bridge = SerialHMIBridge(port="", baud=115200, on_ui_event=lambda _: None)
    buffer = io.BytesIO()

    class DummySerial:
        is_open = True

        def write(self, data: bytes):
            buffer.write(data)

    bridge._ser = DummySerial()
    bridge.send_command({"event": "match_assigned", "your_color": "black", "time_sec": 300})

    line = buffer.getvalue().decode("utf-8")
    assert line.endswith("\n")
    parsed = json.loads(line.strip())
    assert parsed == {"event": "match_assigned", "your_color": "black", "time_sec": 300}