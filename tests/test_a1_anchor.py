from unittest.mock import patch

import pytest

from server_python.config import Settings, derive_settings_from_a1
from server_python.printer_driver import KlipperPrinter, PrinterError, PrinterMotorWorker


def test_derive_settings_from_a1_computes_all_geometry_from_anchor():
    base = Settings(
        cell_size_mm=27.43,
        cell_size_x_mm=27.428571,
        cell_size_y_mm=26.857143,
        board_z_delta_rank8_mm=-4.0,
        z_lift_after_pick_mm=40.0,
        motion_y_max_mm=300.0,
    )
    anchored = derive_settings_from_a1(base, 7.7, 15.0, 16.0)

    assert anchored.board_origin_x_mm == pytest.approx(-6.014286, abs=1e-5)
    assert anchored.board_origin_y_mm == pytest.approx(1.571429, abs=1e-5)
    assert anchored.z_grab_height == 16.0
    assert anchored.z_travel_safe == 56.0
    assert anchored.vision_park_z_mm == 56.0
    # Horizontal midpoint of the board: 7.7 + 3.5 * 27.428571 = 103.70
    assert anchored.park_x_mm == 103.7
    assert anchored.park_y_mm == 300.0
    assert anchored.vision_park_y_mm == 300.0
    # Half a square retreat/approach: 26.857143 / 2 = 13.43
    assert anchored.fork_approach_mm == 13.43
    assert anchored.fork_release_retreat_y_mm == 13.43
    assert anchored.graveyard_first_x_mm == 7.7
    assert anchored.graveyard_row1_y_mm == 241.0
    assert anchored.graveyard_row2_y_mm == 272.0
    assert anchored.graveyard_row3_y_mm == 297.0
    assert anchored.graveyard_z_mm == 9.0


def test_derive_settings_from_a1_rejects_out_of_bounds_anchor():
    base = Settings(cell_size_y_mm=26.857143, motion_y_max_mm=300.0)
    with pytest.raises(ValueError, match="half-square retreat"):
        derive_settings_from_a1(base, 7.7, 5.0, 16.0)
    with pytest.raises(ValueError, match="graveyard row 3"):
        derive_settings_from_a1(base, 7.7, 25.0, 16.0)
    with pytest.raises(ValueError, match="graveyard Z"):
        derive_settings_from_a1(base, 7.7, 15.0, 4.0)


def test_release_a1_and_park_slides_half_square_lifts_and_parks_center_max_y():
    settings = Settings(
        actuator_type="static_fork",
        motion_calibrated=True,
        fork_xy_release_feedrate=3600,
        fork_z_up_empty_feedrate=1500,
        fork_xy_travel_feedrate=4200,
    )
    printer = KlipperPrinter(settings)
    sent = []
    with patch.object(printer, "send_gcode", side_effect=sent.append):
        anchored = printer.release_a1_and_park(7.7, 15.0, 16.0)

    assert anchored.fork_release_retreat_y_mm == 13.43
    assert sent == [
        "G21",
        "G90",
        "G1 X7.70 Y1.57 F3600",
        "M400",
        "G1 Z56.00 F1500",
        "M400",
        "G1 X103.70 Y300.00 F4200",
        "M400",
    ]


def test_execute_transfer_skips_redundant_z_move_before_vision_park():
    printer = KlipperPrinter(Settings(
        actuator_type="static_fork",
        z_travel_safe=56.0,
        vision_park_z_mm=56.0,
        vision_park_y_mm=300.0,
        park_x_mm=103.7,
    ))
    sent = []
    with patch.object(printer, "send_gcode", side_effect=sent.append):
        printer.execute_transfer(
            [{"x_mm": 117.41, "y_mm": 41.86}, {"x_mm": 117.41, "y_mm": 95.57}],
            park_after=True,
        )
    assert sent[-4:] == [
        "G1 Z56.00 F1200",
        "M400",
        "G1 X103.70 Y300.00 F2400",
        "M400",
    ]
    assert sent[-6:-4] != ["G1 Z56.00 F1200", "M400"]


def test_preflight_reset_uses_configured_vision_park():
    printer = KlipperPrinter(Settings(
        actuator_type="static_fork",
        motion_y_min_mm=0.0,
        motion_y_max_mm=300.0,
        park_x_mm=103.7,
        vision_park_y_mm=300.0,
        vision_park_z_mm=56.0,
    ))
    transfer = {
        "type": "transfer",
        "waypoints": [{"x_mm": 80.0, "y_mm": 100.0}, {"x_mm": 110.0, "y_mm": 120.0}],
    }
    printer.preflight_reset_transfers([transfer])

    bad = KlipperPrinter(Settings(
        actuator_type="static_fork",
        motion_y_min_mm=0.0,
        motion_y_max_mm=300.0,
        park_x_mm=103.7,
        vision_park_y_mm=290.0,
        tool_offset_y=-20.0,  # 290 - (-20) = 310 > 300
    ))
    with pytest.raises(PrinterError, match="exceeds safe XY range"):
        bad.preflight_reset_transfers([transfer])


def test_worker_skips_park_for_capture_and_promotion_reserve():
    statuses = []
    worker = PrinterMotorWorker(Settings(motion_calibrated=True), statuses.append)
    try:
        with patch.object(worker.printer, "verify_homed_axes"), patch.object(
            worker.printer, "execute_transfer"
        ) as execute_transfer:
            worker._run_command("p1", "transfer", {"action": "promotion_reserve", "waypoints": [{}, {}]})
            worker._run_command("c1", "transfer", {"action": "capture", "waypoints": [{}, {}]})
            worker._run_command("m1", "transfer", {"action": "move", "waypoints": [{}, {}]})
            worker._run_command("k1", "transfer", {"action": "move", "park_after": False, "waypoints": [{}, {}]})
            worker._run_command("r1", "transfer", {"action": "move", "park_after": True, "waypoints": [{}, {}]})
        assert execute_transfer.call_args_list[0].kwargs == {"park_after": False}
        assert execute_transfer.call_args_list[1].kwargs == {"park_after": False}
        assert execute_transfer.call_args_list[2].kwargs == {"park_after": True}
        assert execute_transfer.call_args_list[3].kwargs == {"park_after": False}
        assert execute_transfer.call_args_list[4].kwargs == {"park_after": True}
    finally:
        worker.stop()
