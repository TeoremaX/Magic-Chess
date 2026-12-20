import pytest
from server_python.path_planner import (
    grid,
    graveyard_slot_xy,
    logical_to_bed_mm,
    logical_to_bed_z_mm,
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


def test_static_fork_calibration_maps_board_and_graveyard_exactly():
    cell_x, cell_y = 27.428571, 26.857143
    origin_x, origin_y = -0.714286, 34.571429

    assert logical_to_bed_mm(
        0, 0, 27.43, origin_x, origin_y,
        cell_size_x_mm=cell_x, cell_size_y_mm=cell_y,
    ) == (13.0, 48.0)
    assert logical_to_bed_mm(
        7, 7, 27.43, origin_x, origin_y,
        cell_size_x_mm=cell_x, cell_size_y_mm=cell_y,
    ) == (205.0, 236.0)
    assert logical_to_bed_z_mm(0, "white", 48.0, -2.0) == 48.0
    assert logical_to_bed_z_mm(7, "white", 48.0, -2.0) == 46.0

    graveyard = {
        "origin_y_mm": origin_y,
        "cell_size_mm": 27.43,
        "cell_size_y_mm": cell_y,
        "first_x_mm": 10.0,
        "step_x_mm": 18.0,
        "columns": 12,
        "rows": 2,
        "gap_y_mm": 24.571429,
        "step_y_mm": 18.0,
        "piece_radius_mm": 7.7,
        "x_min_mm": 0.0,
        "x_max_mm": 218.0,
        "y_min_mm": 0.0,
        "y_max_mm": 300.0,
    }
    assert graveyard_slot_xy(0, **graveyard) == (10.0, 274.0)
    assert graveyard_slot_xy(11, **graveyard) == (208.0, 274.0)
    assert graveyard_slot_xy(12, **graveyard) == (10.0, 292.0)
    assert graveyard_slot_xy(23, **graveyard) == (208.0, 292.0)


def test_calibrated_capture_plan_uses_piece_specific_z_and_retreat():
    commands = plan_actions(
        {
            "moves": [{"from": "e4", "to": "d5"}],
            "removals": [{"at": "d5"}],
        },
        {"e4", "d5"},
        allow_offboard=True,
        overhead=True,
        available_graveyard_slots=[12],
        cell_size_mm=27.43,
        cell_size_x_mm=27.428571,
        cell_size_y_mm=26.857143,
        origin_x_mm=-0.714286,
        origin_y_mm=34.571429,
        graveyard_first_x_mm=10.0,
        graveyard_step_x_mm=18.0,
        graveyard_columns=12,
        graveyard_rows=2,
        graveyard_side="back",
        graveyard_gap_y_mm=24.571429,
        graveyard_step_y_mm=18.0,
        graveyard_piece_radius_mm=7.7,
        x_min_mm=0.0,
        x_max_mm=218.0,
        y_min_mm=0.0,
        y_max_mm=300.0,
        fork_release_retreat_y_mm=12.0,
        board_z_row1_mm=48.0,
        board_z_delta_rank8_mm=-2.0,
        graveyard_z_mm=41.5,
    )

    capture = commands[0]
    assert capture["waypoints"][0]["z_mm"] == 46.86
    assert capture["waypoints"][-1] == {
        "slot": 12,
        "x_mm": 10.0,
        "y_mm": 292.0,
        "z_mm": 41.5,
        "retreat_mm": 12.0,
        "retreat_direction_y": -1,
    }


def test_graveyard_slots_use_two_rows_and_keep_promotion_reserves():
    assert graveyard_slot_xy(0) == (10.0, 252.5)
    assert graveyard_slot_xy(11) == (208.0, 252.5)
    assert graveyard_slot_xy(12) == (10.0, 280.0)
    assert graveyard_slot_xy(16) == (82.0, 280.0)
    assert graveyard_slot_xy(20) == (154.0, 280.0)
    assert graveyard_slot_xy(23) == (208.0, 280.0)


def test_graveyard_coordinates_follow_configured_border_gap_spacing_and_limits():
    assert graveyard_slot_xy(
        0,
        origin_y_mm=20.0,
        first_x_mm=25.0,
        step_x_mm=17.0,
        board_border_y_mm=15.0,
        gap_y_mm=10.0,
        step_y_mm=18.0,
        x_min_mm=0.0,
        x_max_mm=240.0,
        y_min_mm=0.0,
        y_max_mm=300.0,
    ) == (25.0, 265.0)
    assert graveyard_slot_xy(
        12,
        origin_y_mm=20.0,
        first_x_mm=25.0,
        step_x_mm=17.0,
        board_border_y_mm=15.0,
        gap_y_mm=10.0,
        step_y_mm=18.0,
        x_min_mm=0.0,
        x_max_mm=240.0,
        y_min_mm=0.0,
        y_max_mm=300.0,
    ) == (25.0, 283.0)


def test_graveyard_layout_can_change_shape_while_preserving_24_slots():
    assert graveyard_slot_xy(
        8,
        columns=8,
        rows=3,
        step_x_mm=18.0,
        step_y_mm=18.0,
    ) == (10.0, 270.5)


def test_graveyard_rejects_slots_whose_piece_bases_exceed_safe_limits():
    with pytest.raises(PathUnavailable, match="outside safe XY limits"):
        graveyard_slot_xy(
            23,
            origin_y_mm=18.75,
            board_border_y_mm=15.0,
            gap_y_mm=13.75,
            y_max_mm=300.0,
        )


def test_graveyard_rejects_overlapping_piece_spacing():
    with pytest.raises(PathUnavailable, match="Invalid graveyard geometry"):
        graveyard_slot_xy(0, gap_y_mm=7.0)


def test_board_coordinates_use_configured_safe_axis_limits():
    with pytest.raises(PathUnavailable, match="outside safe XY limits"):
        logical_to_bed_mm(
            7, 7,
            origin_x_mm=0.0,
            origin_y_mm=0.0,
            x_max_mm=200.0,
            y_max_mm=300.0,
        )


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
        "retreat_direction_y": -1,
    }


def test_capture_plan_uses_configured_board_border_and_graveyard_gap():
    commands = plan_actions(
        {
            "moves": [{"from": "e4", "to": "d5"}],
            "removals": [{"at": "d5"}],
        },
        {"e4", "d5"},
        allow_offboard=True,
        overhead=True,
        origin_y_mm=20.0,
        board_border_y_mm=15.0,
        graveyard_gap_y_mm=10.0,
        graveyard_step_y_mm=18.0,
        x_max_mm=240.0,
    )

    assert commands[0]["waypoints"][-1]["y_mm"] == 265.0


def test_front_graveyard_uses_boardward_release_direction():
    commands = plan_actions(
        {
            "moves": [{"from": "e4", "to": "d5"}],
            "removals": [{"at": "d5"}],
        },
        {"e4", "d5"},
        allow_offboard=True,
        overhead=True,
        origin_y_mm=80.0,
        board_border_y_mm=10.0,
        graveyard_gap_y_mm=10.0,
        graveyard_side="front",
    )

    assert commands[0]["waypoints"][-1]["y_mm"] == 60.0
    assert commands[0]["waypoints"][-1]["retreat_direction_y"] == 1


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
