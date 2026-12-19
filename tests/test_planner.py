import pytest
from server_python.path_planner import (
    grid,
    graveyard_slot_xy,
    logical_to_bed_mm,
    route,
    plan_actions,
    PathUnavailable,
)


def test_grid():
    assert grid("a1") == (0, 0)
    assert grid("h8") == (7, 7)
    with pytest.raises(ValueError): grid("i8")


def test_default_cell_size_maps_square_centers():
    assert logical_to_bed_mm(0, 0) == (12.75, 32.5)
    assert logical_to_bed_mm(7, 7) == (205.25, 225.0)


def test_graveyard_slots_use_two_rows_and_keep_promotion_reserves():
    assert graveyard_slot_xy(0) == (10.0, 252.5)
    assert graveyard_slot_xy(11) == (208.0, 252.5)
    assert graveyard_slot_xy(12) == (10.0, 280.0)
    assert graveyard_slot_xy(16) == (82.0, 280.0)
    assert graveyard_slot_xy(20) == (154.0, 280.0)
    assert graveyard_slot_xy(23) == (208.0, 280.0)


def test_direct_path():
    assert route((4, 1), (4, 3), set()) == [(4, 1), (4, 2), (4, 3)]


def test_occupied_destination_rejected():
    with pytest.raises(PathUnavailable):
        route((0, 0), (1, 0), {(1, 0)})


def test_simple_move():
    out = plan_actions({"moves": [{"from": "e2", "to": "e4"}], "removals": []}, {"e2"})
    assert out[0]["waypoints"] == [{"x": 4, "y": 1}, {"x": 4, "y": 2}, {"x": 4, "y": 3}]


def test_capture_requires_calibration():
    with pytest.raises(PathUnavailable):
        plan_actions({"moves": [{"from": "e4", "to": "d5"}], "removals": [{"at": "d5"}]}, {"e4", "d5"})


def test_capture_uses_next_safe_graveyard_slot():
    actions = {
        "moves": [{"from": "e4", "to": "d5"}],
        "removals": [{"at": "d5"}],
    }
    commands = plan_actions(
        actions,
        {"e4", "d5"},
        allow_offboard=True,
        overhead=True,
    )

    assert commands[0]["action"] == "capture"
    assert commands[0]["waypoints"][-1] == {
        "slot": 0,
        "x_mm": 10.0,
        "y_mm": 252.5,
        "retreat_mm": 12.0,
    }


def test_capture_is_rejected_when_all_graveyard_slots_are_occupied():
    actions = {
        "moves": [{"from": "e4", "to": "d5"}],
        "removals": [{"at": "d5"}],
    }
    with pytest.raises(PathUnavailable, match="no empty physical slot"):
        plan_actions(
            actions,
            {"e4", "d5"},
            allow_offboard=True,
            overhead=True,
            available_graveyard_slots=[],
        )


def test_promotion_uses_existing_piece_slot_and_replaces_it_with_pawn():
    commands = plan_actions(
        {"moves": [{"from": "a7", "to": "a8"}], "removals": []},
        {"a7"},
        overhead=True,
        available_graveyard_slots=[],
        promotion_piece="queen",
        promotion_reserve_slot=20,
    )

    assert [command["action"] for command in commands] == [
        "promotion_reserve",
        "promotion_pawn",
    ]
    assert commands[0]["waypoints"][0]["graveyard_slot"] == 20
    assert commands[1]["waypoints"][-1]["slot"] == 20


def test_capture_promotion_requires_a_free_slot_for_the_captured_piece():
    with pytest.raises(PathUnavailable, match="no empty physical slot"):
        plan_actions(
            {
                "moves": [{"from": "a7", "to": "b8"}],
                "removals": [{"at": "b8"}],
            },
            {"a7", "b8"},
            allow_offboard=True,
            overhead=True,
            available_graveyard_slots=[],
            promotion_piece="queen",
            promotion_reserve_slot=20,
        )
