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
    assert resolve_point("cap15", args) == graveyard_slot_xy(15)
    assert resolve_point("reswq1", args) == graveyard_slot_xy(16)
    with pytest.raises(ValueError, match="reservados"):
        resolve_point("cap16", args)


def test_fork_move_uses_separate_pick_approach_and_release_retreat():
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

    assert steps[2][1][0] == "G1 X122.75 Y18.00 F1800"
    assert steps[3][1][0] == "G1 Z24.50 F300"
    assert steps[4][1][0] == "G1 X122.75 Y45.50 F900"
    assert steps[8][1][0] == "G1 X122.75 Y88.50 F3600"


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

    assert steps[3][1][0] == "G1 Z48.00 F300"
    assert steps[5][1][0] == "G1 Z88.00 F300"
    assert steps[7][1][0] == "G1 Z41.50 F300"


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
