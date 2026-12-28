"""Offline checks for intended joints vs. independent contact surfaces."""
import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / "console/internal/previs/inspection.py"
spec = importlib.util.spec_from_file_location("colabone_inspection", path)
inspection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspection)


@pytest.mark.parametrize(("part", "other", "check"), [
    ("Index 2", "Index 3", False),
    ("Thumb 1", "Wrist", False),
    ("Index 1", "Knuckles", False),
    ("Index 1", "Middle 1", False),
    ("Wrist", "Forearm", False),
    ("Thumb 3", "Index 3", True),
    ("Index 2", "Middle 3", True),
    ("Ring 3", "Forearm", True),
    ("Little 2", "Elbow", True),
    ("Index 3", "Wrist", True),
])
def test_hand_contacts_exempt_linked_joints_only(part, other, check):
    pair = inspection.colabone_check_pair
    assert pair("1:-1", part, "1:-1", other) == check
    assert pair("1:-1", part, "1:1", other)
    assert pair("1:-1", part, "2:-1", other)
    assert pair("1:-1", part, None, other)


def test_separation_rejects_a_missed_prop_or_hand_at_the_declared_frame():
    class Surface:
        def __init__(self, position):
            self.position = position

        def find_nearest(self, position, tolerance):
            return (position if abs(self.position-position) <= tolerance else None,)

    def surfaces(parts):
        return parts, Surface(parts[0])

    hands = {"1:-1": [0.1], "2:1": [0.129]}
    items = {"letter": 0.103}
    verify = inspection.colabone_verify_touch
    assert verify(surfaces, hands, items, 45, (1, -1), "letter") is None
    assert verify(surfaces, hands, items, 45, (1, -1), (2, 1)) == {
        "frame": 45, "actor": 1, "side": -1, "other": "Actor2.Left", "miss": True,
    }
