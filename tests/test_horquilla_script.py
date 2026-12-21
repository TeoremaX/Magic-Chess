from argparse import Namespace

import pytest

from server_python.config import Settings
from scripts import test_horquilla as horquilla
from scripts.test_horquilla import (
    build_move_steps,
    graveyard_slot_xy,
    resolve_point,
    run_steps,
)


def test_capture_slots_stop_before_promotion_reserves():
    args = Namespace(a1_x=12.75, a1_y=18.0, cell_x=27.5, cell_y=27.5, black=False)
    assert resolve_point("cap27", args) == graveyard_slot_xy(27)
    assert resolve_point("reswq1", args) == graveyard_slot_xy(28)
    assert resolve_point("reswq2", args) == graveyard_slot_xy(29)
    assert resolve_point("reswr", args) == graveyard_slot_xy(30)
    with pytest.raises(ValueError, match="reservados"):
        resolve_point("cap28", args)


def test_default_settings_reflect_the_staged_calibration():
    settings = Settings()

    assert (settings.effective_cell_size_x_mm, settings.effective_cell_size_y_mm) == (
        27.428571, 26.857143
    )
    assert (settings.board_origin_x_mm, settings.board_origin_y_mm) == (-6.014286, 1.571429)
    assert settings.board_z_delta_rank8_mm == -4.0
    assert (settings.graveyard_columns, settings.graveyard_rows) == (12, 3)
    assert (settings.graveyard_first_x_mm, settings.graveyard_step_x_mm) == (7.7, 18.0)
    assert (settings.graveyard_gap_y_mm, settings.graveyard_step_y_mm) == (24.571429, 25.0)
    assert (
        horquilla.GRAVEYARD_ROW1_Y,
        horquilla.GRAVEYARD_ROW2_Y,
        horquilla.GRAVEYARD_ROW3_Y,
        horquilla.GRAVEYARD_STEP_Y,
    ) == (241.0, 272.0, 297.0, 25.0)
    assert [horquilla.graveyard_slot_xy(slot)[1] for slot in (0, 12, 24)] == [
        241.0, 272.0, 297.0
    ]
    assert [horquilla.graveyard_slot_xy(slot)[0] for slot in range(24, 31)] == [
        25.7, 43.7, 61.7, 79.7, 97.7, 151.7, 169.7
    ]
    assert settings.graveyard_z_mm == 7.5
    assert (settings.effective_z_grab_height, settings.z_travel_safe) == (15.0, 55.0)
    assert settings.z_lift_after_pick_mm == 40.0
    assert settings.fork_xy_travel_feedrate == 2400
    assert settings.fork_xy_approach_feedrate == 750
    assert settings.fork_xy_release_feedrate == 1200
    assert settings.fork_z_up_piece_feedrate == 600
    assert settings.fork_z_up_empty_feedrate == 1200
    assert settings.fork_z_down_feedrate == 450
    assert settings.motion_calibrated is False


def test_calibration_report_keeps_a1_inside_the_nonnegative_x_range(monkeypatch, capsys):
    monkeypatch.setattr(horquilla, "X_MIN", 0.0)
    monkeypatch.setattr(horquilla, "X_MAX", 218.0)

    horquilla.cmd_calibrate([7.7, 15.0, 199.7, 203.0], 12.0)

    output = capsys.readouterr().out
    assert "MAGIC_BOARD_ORIGIN_X_MM=-6.014286" in output
    assert "MAGIC_BOARD_ORIGIN_Y_MM=1.571429" in output


def test_fork_move_uses_separate_pick_approach_and_release_retreat(monkeypatch):
    monkeypatch.setattr(
        horquilla,
        "SETTINGS",
        Settings(board_z_delta_rank8_mm=0.0, z_grab_height=24.5),
    )
    args = Namespace(
        a1_x=12.75,
        a1_y=18.0,
        cell_x=27.5,
        cell_y=27.5,
        black=False,
        z_board=0.0,
        z_grab=24.5,
        z_travel=75.0,
        approach=27.5,
        slide_y=12.0,
    )
    steps = build_move_steps("e2", "e4", args)

    assert steps[1][1][0] == "G1 Z75.00 F1200"
    assert steps[2][1][0] == "G1 X122.75 Y18.00 F2400"
    assert steps[3][1][0] == "G1 Z24.50 F450"
    assert steps[4][1][0] == "G1 X122.75 Y45.50 F750"
    assert steps[5][1][0] == "G1 Z75.00 F600"
    assert steps[7][1][0] == "G1 Z24.50 F450"
    assert steps[8][1][0] == "G1 X122.75 Y88.50 F1200"
    assert steps[9][1][0] == "G1 Z75.00 F1200"


def test_fork_script_uses_board_slope_and_graveyard_height(monkeypatch):
    monkeypatch.setattr(
        horquilla,
        "SETTINGS",
        Settings(
            board_z_delta_rank8_mm=-2.0,
            z_grab_height=48.0,
            z_lift_after_pick_mm=40.0,
            graveyard_z_mm=41.5,
        ),
    )
    args = Namespace(
        a1_x=13.0,
        a1_y=48.0,
        cell_x=27.428571,
        cell_y=26.857143,
        black=False,
        z_board=0.0,
        z_grab=48.0,
        z_travel=88.0,
        approach=27.5,
        slide_y=12.0,
    )

    steps = build_move_steps("a1", "cap0", args)

    assert steps[1][1][0] == "G1 Z88.00 F1200"
    assert steps[3][1][0] == "G1 Z48.00 F450"
    assert steps[5][1][0] == "G1 Z88.00 F600"
    assert steps[7][1][0] == "G1 Z41.50 F450"
    assert steps[9][1][0] == "G1 Z88.00 F1200"


def test_physical_script_run_requires_step_mode():
    with pytest.raises(RuntimeError, match="must use --step"):
        run_steps([], "http://printer.local", send=True, step_mode=False)


def test_physical_script_checks_homed_axes_before_sending(monkeypatch):
    def reject_unhomed_axes(_url):
        raise RuntimeError("XYZ coordinates are not initialized")

    monkeypatch.setattr("scripts.test_horquilla.require_homed_axes", reject_unhomed_axes)
    monkeypatch.setattr(
        "scripts.test_horquilla.SETTINGS",
        Namespace(motion_calibrated=True),
    )
    with pytest.raises(RuntimeError, match="XYZ coordinates are not initialized"):
        run_steps(
            [("test", ["G1 X1"])],
            "http://printer.local",
            send=True,
            step_mode=True,
        )


def test_physical_script_blocks_unvalidated_transfer():
    with pytest.raises(RuntimeError, match="until the geometry has been calibrated"):
        run_steps(
            [("test", ["G1 X1"])],
            "http://printer.local",
            send=True,
            step_mode=True,
        )
