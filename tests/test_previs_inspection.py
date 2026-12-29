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


def test_thin_rim_needs_all_support_planes_even_inside_the_bounds():
    # A knuckle near the edge of a flat brim is on the inner side of one
    # adjacent facet and the outer side of the next one.
    center = (-.215, -.014, 1.683)
    offsets = ((.185, 0, 0), (0, .163, 0), (-.185, 0, 0), (0, -.163, 0),
               (0, 0, .0155), (0, 0, -.0155))
    vertices = [tuple(c + d for c, d in zip(center, offset)) for offset in offsets]
    faces = [(i, (i + 1) % 4, pole) for pole in (4, 5) for i in range(4)]
    contains = inspection.colabone_convex_contains
    assert not contains((-.104, -.174, 1.653), center, vertices, faces)
    assert not contains((-.104, -.155, 1.679), center, vertices, faces)
    assert contains((-.135, -.055, 1.681), center, vertices, faces)
    assert contains(center, center, vertices, faces)


@pytest.mark.parametrize("sign", (1, -1))
def test_rotated_or_reflected_box_preserves_enclosure_and_surface_threshold(sign):
    # The origin stays inside even when negative scale reverses the winding.
    def pose(x, y, z):
        return (.7 + .8 * sign * x - .6 * y, -.3 + .6 * sign * x + .8 * y, 1.4 + z)

    center = pose(0, 0, 0)
    vertices = [pose(x, y, z) for z in (-.007, .007)
                for x, y in ((-.2, -.03), (.2, -.03), (.2, .03), (-.2, .03))]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    contains = inspection.colabone_convex_contains
    assert contains(pose(.155, .022, .003), center, vertices, faces)
    assert contains(pose(0, 0, .00698), center, vertices, faces)
    assert not contains(pose(0, 0, .006995), center, vertices, faces)
    assert not contains(pose(0, .035, 0), center, vertices, faces)
    assert not contains(center, center, vertices, [(0, 0, 0)])
