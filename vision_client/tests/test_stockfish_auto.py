import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from stockfish_auto import request_if_due
from hardware_state import frame

class AutoTests(unittest.TestCase):
    def core(self, **overrides):
        state = dict(mode="engine", turn="black", expected=None, outcome=None,
                     fault="", sending=False)
        state.update(overrides)
        def request():
            state["expected"] = "e7e5"
            return state
        return SimpleNamespace(lock=threading.RLock(), switching=False,
            status=lambda: state, engine_api=Mock(side_effect=request))

    def test_requests_black_only_once(self):
        c = self.core()
        self.assertTrue(request_if_due(c))
        self.assertFalse(request_if_due(c))
        c.engine_api.assert_called_once()

    def test_never_requests_in_other_states(self):
        for state in [dict(mode="local"), dict(mode="remote"), dict(mode="lichess"),
                      dict(turn="white"), dict(expected="e7e5"), dict(outcome="1-0"),
                      dict(fault="ERROR"), dict(sending=True)]:
            with self.subTest(state=state):
                c = self.core(**state)
                self.assertFalse(request_if_due(c))
                c.engine_api.assert_not_called()

    def test_no_request_during_reset(self):
        c = self.core(); c.switching = True
        self.assertFalse(request_if_due(c))
        c.engine_api.assert_not_called()

    def test_engine_display(self):
        with patch("hardware_state.board_info", return_value=("-", "----", "ULTIMA", False, False)):
            self.assertEqual(frame(dict(mode="engine", turn="black",
                camera_connected=True)).split("|")[1], "ESPERA MOTOR")
