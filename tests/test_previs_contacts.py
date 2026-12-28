"""Pure geometry checks for the two Blender animation paths."""
import importlib.util
import math
from pathlib import Path

import pytest


path = Path(__file__).resolve().parents[1] / "console/internal/previs/contacts.py"
spec = importlib.util.spec_from_file_location("colabone_contacts", path)
contacts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contacts)


def _palm(x=0, y=0, z=0, tilt=0):
    s, c = math.sin(tilt), math.cos(tilt)
    axes = ((c, 0, -s), (0, 1, 0), (s, 0, c))
    return contacts.ColabOneContact((x, y, z), axes, (.081, .0415, .0225))


def test_actor_tints_are_distinct_even_outside_first_four_slots():
    colors = [contacts.colabone_actor_rgb(slot) for slot in range(1, 257)]
    assert len(colors) == len(set(colors))
    assert all(0 <= v <= 1 for rgb in colors for v in rgb)
    assert all(math.dist(x, y) > .35 for i, x in enumerate(colors[:4]) for y in colors[:i])
    assert [contacts.colabone_actor_rgb(slot) for slot in [3, 1]] == [colors[2], colors[0]]


def test_touching_surfaces_and_distant_hands_are_not_moved():
    palm = _palm()
    for other in [_palm(z=.045), _palm(x=.162), _palm(y=.083), _palm(z=.5)]:
        assert palm.correction(other) is None


@pytest.mark.parametrize("other", [
    _palm(z=.013), _palm(x=.14), _palm(y=.06), _palm(),
    _palm(.04, .016, .01, tilt=.7),
])
def test_crossed_palms_separate_without_changing_their_shared_contact_center(other):
    first = _palm()
    direction, depth = first.correction(other)
    assert math.hypot(*direction) == pytest.approx(1)
    assert 0 < depth < .09
    if other.point == (0, 0, .013):
        assert depth == pytest.approx(.032)
        assert direction == (0, 0, -1)
    center = tuple(x+y for x, y in zip(first.point, other.point))
    first.point = tuple(x + depth*d/2 for x, d in zip(first.point, direction))
    other.point = tuple(x - depth*d/2 for x, d in zip(other.point, direction))
    assert first.correction(other) is None
    assert tuple(x+y for x, y in zip(first.point, other.point)) == pytest.approx(center)


def test_blocked_hand_stays_on_its_previous_side_at_a_tie():
    point = _palm(z=.01)
    direction, _ = _palm().correction(point)
    assert _palm().correction(_palm(), direction)[0] == direction
