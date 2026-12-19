from argparse import Namespace

import pytest

from scripts.test_horquilla import graveyard_slot_xy, resolve_point


def test_capture_slots_stop_before_promotion_reserves():
    args = Namespace(a1_x=12.75, a1_y=18.0, cell_x=27.5, cell_y=27.5, black=False)
    assert resolve_point("cap15", args) == graveyard_slot_xy(15)
    assert resolve_point("reswq1", args) == graveyard_slot_xy(16)
    with pytest.raises(ValueError, match="reservados"):
        resolve_point("cap16", args)
