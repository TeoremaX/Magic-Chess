import io
import json
import urllib.error
from unittest.mock import MagicMock, patch
import chess
import pytest

from server_python.config import Settings
from server_python.occupancy import occupied_squares
from server_python.printer_driver import MarlinPrinter, PrinterError, PrinterMotorWorker
from server_python.serial_hmi_bridge import SerialHMIBridge
from server_python.session_manager import GameSession


def test_black_board_rotation_plans_180_degree_coordinates(tmp_path):
    settings = Settings(
        board_id="board_test",
        remote_peer_id="peer_test",
        mode="remote",
        board_color="white",
        actuator_type="static_fork",
        printer_enabled=True,
        motion_calibrated=True,
        cell_size_mm=27.5,
        cell_size_x_mm=27.5,
        cell_size_y_mm=27.5,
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
    # e2 (4,1) rotado 180° -> (3,6) => X=141.25 mm, Y=248.75 mm
    assert (wp_origin["x_mm"], wp_origin["y_mm"]) == (141.25, 248.75)
    # e4 (4,3) rotado 180° -> (3,4) => X=141.25 mm, Y=193.75 mm
    assert (wp_dest["x_mm"], wp_dest["y_mm"]) == (141.25, 193.75)


def test_static_fork_full_cell_pick_and_place_sequence_gcode():
    settings = Settings(
        actuator_type="static_fork",
        cell_size_mm=27.5,
        tool_offset_x=0.0,
        tool_offset_y=-28.0,
        z_travel_safe=62.0,
        z_grab_height=24.5,
        z_lift_after_pick_mm=100.0,
    )
    sent_gcode = []

    def capture_command(command: str, *args, **kwargs):
        sent_gcode.append(command)

    printer = MarlinPrinter(settings)
    with patch.object(printer, "send_gcode", side_effect=capture_command):
        printer.execute_transfer(
            [{"x_mm": 132.5, "y_mm": 232.5}, {"x_mm": 132.5, "y_mm": 182.5}],
            park_after=False,
        )

    xy_moves = [cmd for cmd in sent_gcode if cmd.startswith("G1 X")]
    assert xy_moves == [
        "G1 X132.50 Y233.00 F2400",
        "G1 X132.50 Y260.50 F750",
        "G1 X132.50 Y210.50 F2400",
        "G1 X132.50 Y198.50 F1200",
    ]
    z_moves = [cmd for cmd in sent_gcode if cmd.startswith("G1 Z")]
    assert z_moves == [
        "G1 Z62.00 F1200",
        "G1 Z24.50 F450",
        "G1 Z124.50 F600",
        "G1 Z24.50 F450",
        "G1 Z62.00 F1200",
    ]


def test_static_fork_park_uses_empty_z_and_xy_travel_speeds():
    printer = MarlinPrinter(Settings(actuator_type="static_fork"))
    sent_gcode = []

    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
        printer.park()

    assert sent_gcode == [
        "G1 Z55.00 F1200",
        "M400",
        "G1 X109.00 Y290.00 F2400",
        "M400",
    ]


def test_static_fork_transfer_finishes_at_vision_park():
    printer = MarlinPrinter(Settings(actuator_type="static_fork"))
    sent_gcode = []

    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
        printer.execute_transfer(
            [{"x_mm": 132.5, "y_mm": 232.5}, {"x_mm": 132.5, "y_mm": 182.5}],
            park_after=True,
        )

    assert sent_gcode[-4:] == [
        "G1 Z55.00 F1200",
        "M400",
        "G1 X109.00 Y0.00 F2400",
        "M400",
    ]


def test_physical_board_reset_executes_transfers_and_parks_at_safe_vision_park():
    printer = MarlinPrinter(Settings(
        actuator_type="static_fork",
        vision_park_y_mm=290.0,
    ))
    sent_gcode = []
    transfer = {
        "type": "transfer",
        "waypoints": [{"x_mm": 80.0, "y_mm": 100.0}, {"x_mm": 110.0, "y_mm": 120.0}],
    }

    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append), patch.object(
        printer, "execute_transfer"
    ) as execute_transfer:
        printer.reset_board_physically([transfer])

    execute_transfer.assert_called_once_with(transfer["waypoints"], park_after=False)
    assert sent_gcode[-4:] == [
        "G1 Z55.00 F1200",
        "M400",
        "G1 X109.00 Y290.00 F2400",
        "M400",
    ]


def test_static_fork_uses_waypoint_heights_and_validates_both_before_motion():
    settings = Settings(
        actuator_type="static_fork",
        z_travel_safe=88.0,
        z_grab_height=48.0,
        z_lift_after_pick_mm=40.0,
        motion_z_max_mm=200.0,
    )
    sent_gcode = []
    printer = MarlinPrinter(settings)
    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
        printer.execute_transfer(
            [
                {"x_mm": 132.5, "y_mm": 232.5, "z_mm": 48.0},
                {"x_mm": 132.5, "y_mm": 274.0, "z_mm": 41.5},
            ],
            park_after=False,
        )

    assert [command for command in sent_gcode if command.startswith("G1 Z")] == [
        "G1 Z88.00 F1200",
        "G1 Z48.00 F450",
        "G1 Z88.00 F600",
        "G1 Z41.50 F450",
        "G1 Z88.00 F1200",
    ]

    sent_gcode.clear()
    invalid_transfers = [
        [
            {"x_mm": 132.5, "y_mm": 232.5, "z_mm": 201.0},
            {"x_mm": 132.5, "y_mm": 274.0, "z_mm": 41.5},
        ],
        [
            {"x_mm": 132.5, "y_mm": 232.5, "z_mm": 48.0},
            {"x_mm": 132.5, "y_mm": 274.0, "z_mm": 201.0},
        ],
    ]
    for waypoints in invalid_transfers:
        with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
            with pytest.raises(PrinterError, match="outside safe Z bounds"):
                printer.execute_transfer(waypoints, park_after=False)
    assert sent_gcode == []


def test_static_fork_rejects_lift_outside_z_range_before_moving():
    settings = Settings(
        actuator_type="static_fork",
        z_grab_height=300.0,
        z_lift_after_pick_mm=100.0,
    )
    sent_gcode = []

    printer = MarlinPrinter(settings)
    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
        with pytest.raises(PrinterError, match="outside safe Z bounds"):
            printer.execute_transfer(
                [{"x_mm": 132.5, "y_mm": 232.5}, {"x_mm": 132.5, "y_mm": 182.5}],
                park_after=False,
            )

    assert sent_gcode == []


def test_static_fork_uses_measured_board_and_neck_heights_with_tool_offset():
    settings = Settings(
        actuator_type="static_fork",
        board_surface_z_mm=114.0,
        neck_engage_height_mm=9.0,
        tool_offset_z_mm=33.0,
        z_grab_height=None,
        z_travel_safe=177.0,
        z_lift_after_pick_mm=100.0,
    )
    sent_gcode = []
    printer = MarlinPrinter(settings)
    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
        printer.execute_transfer(
            [{"x_mm": 132.5, "y_mm": 232.5}, {"x_mm": 132.5, "y_mm": 182.5}],
            park_after=False,
        )

    z_moves = [command for command in sent_gcode if command.startswith("G1 Z")]
    assert z_moves == [
        "G1 Z210.00 F1200",
        "G1 Z156.00 F450",
        "G1 Z256.00 F600",
        "G1 Z156.00 F450",
        "G1 Z210.00 F1200",
    ]


def test_static_fork_uses_front_graveyard_release_direction():
    printer = MarlinPrinter(Settings(actuator_type="static_fork"))
    sent_gcode = []
    with patch.object(printer, "send_gcode", side_effect=sent_gcode.append):
        printer.execute_transfer(
            [
                {"x_mm": 132.5, "y_mm": 100.0},
                {"slot": 0, "x_mm": 132.5, "y_mm": 30.0,
                 "retreat_mm": 12.0, "retreat_direction_y": 1},
            ],
            park_after=False,
        )

    assert "G1 X132.50 Y42.00 F1200" in sent_gcode


def test_printer_driver_uses_configured_xy_motion_limits():
    settings = Settings(motion_x_max_mm=130.0)
    printer = MarlinPrinter(settings)

    with pytest.raises(PrinterError, match=r"X=\[0,130\]"):
        printer._machine_xy_target(132.5, 100.0)


def test_settings_reject_inverted_motion_limits():
    with pytest.raises(ValueError, match="Motion X minimum"):
        Settings(motion_x_min_mm=220.0, motion_x_max_mm=218.0)


def test_graveyard_layout_must_match_calibrated_physical_capacity():
    with pytest.raises(ValueError, match="12 columns and 3 rows"):
        Settings(graveyard_columns=9, graveyard_rows=4)
    with pytest.raises(ValueError, match="12 columns and 3 rows"):
        Settings(graveyard_columns=10, graveyard_rows=2)


def test_moonraker_driver_posts_gcode_as_script():
    printer = MarlinPrinter(Settings(moonraker_url="http://printer.local/"))
    response = MagicMock()
    response.read.return_value = b'{"result": ""}'
    response.__enter__.return_value = response

    with patch("server_python.printer_driver.urllib.request.urlopen", return_value=response) as request:
        printer.send_gcode("G1 X10")

    posted_request = request.call_args.args[0]
    assert posted_request.full_url == "http://printer.local/printer/gcode/script"
    assert posted_request.method == "POST"
    assert json.loads(posted_request.data) == {"script": "G1 X10"}


def test_moonraker_http_error_is_reported():
    printer = MarlinPrinter(Settings(moonraker_url="http://printer.local"))
    error = urllib.error.HTTPError(
        "http://printer.local/printer/gcode/script",
        400,
        "Bad Request",
        {},
        io.BytesIO(b'{"error": "invalid G-code"}'),
    )

    with patch("server_python.printer_driver.urllib.request.urlopen", side_effect=error):
        with pytest.raises(PrinterError, match="HTTP 400"):
            printer.send_gcode("G1 X10")


def test_moonraker_driver_requires_all_axes_to_be_initialized():
    printer = MarlinPrinter(Settings(moonraker_url="http://printer.local"))
    response = MagicMock()
    response.read.return_value = b'{"result": {"status": {"toolhead": {"homed_axes": "xy"}}}}'
    response.__enter__.return_value = response

    with patch("server_python.printer_driver.urllib.request.urlopen", return_value=response):
        with pytest.raises(PrinterError, match=r"idle_timeout.*printer\.cfg.*home the axes manually"):
            printer.verify_homed_axes()


def test_printer_worker_blocks_motion_until_calibrated():
    statuses = []
    worker = PrinterMotorWorker(Settings(motion_calibrated=False), statuses.append)
    try:
        with patch.object(worker.printer, "execute_transfer") as execute_transfer:
            worker._run_command("move-1", "transfer", {"waypoints": [{}, {}]})
        execute_transfer.assert_not_called()
        assert statuses == [{
            "command_id": "move-1",
            "state": "error",
            "detail": "Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1",
        }]
    finally:
        worker.stop()


def test_printer_worker_checks_manual_coordinates_before_transfer():
    statuses = []
    worker = PrinterMotorWorker(Settings(motion_calibrated=True), statuses.append)
    try:
        with patch.object(
            worker.printer, "verify_homed_axes",
            side_effect=PrinterError("Klipper coordinates are not initialized"),
        ), patch.object(worker.printer, "execute_transfer") as execute_transfer:
            worker._run_command("move-2", "transfer", {"waypoints": [{}, {}]})
        execute_transfer.assert_not_called()
        assert statuses[0]["state"] == "error"
        assert "coordinates are not initialized" in statuses[0]["detail"]
    finally:
        worker.stop()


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
