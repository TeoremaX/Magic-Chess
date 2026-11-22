import pytest
from server_python.path_planner import grid, route, plan_actions, PathUnavailable


def test_grid():
    assert grid("a1") == (0, 0)
    assert grid("h8") == (7, 7)
    with pytest.raises(ValueError): grid("i8")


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
