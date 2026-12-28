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

@pytest.mark.parametrize("curl", [0, .25, .65, 1])
def test_each_hand_has_four_articulated_fingers_and_an_opposing_thumb(curl):
    right = list(contacts.colabone_fingers(-1, curl))
    left = list(contacts.colabone_fingers(1, curl))
    assert [n for n, _, _ in right] == ["Index", "Middle", "Ring", "Little", "Thumb"]
    for (name, joints, radius), (other, mirrored, width) in zip(right, left):
        assert name == other and radius == width
        assert len(joints) == 4
        assert [(x, -y, z) for x, y, z in joints] == mirrored
        assert all(math.dist(a, b) > .01 for a, b in zip(joints, joints[1:]))
        assert all(math.hypot(*point) + radius < .128 for point in joints)
    # A flat hand must be able to support the underside of a prop.
    if curl == 0:
        assert all(z + radius < .021 for _, joints, radius in right for _, _, z in joints)
        assert right[1][1][-1][0] > right[0][1][-1][0] > right[3][1][-1][0]


def test_closing_the_hand_preserves_finger_lengths_and_opposes_the_thumb():
    opened, closed = [list(contacts.colabone_fingers(-1, v)) for v in (0, 1)]
    for (_, a, _), (_, b, _) in zip(opened[:-1], closed[:-1]):
        def bones(points):
            return [math.dist(x, y) for x, y in zip(points, points[1:])]
        assert bones(a) == pytest.approx(bones(b))
        assert b[-1][0] < a[-1][0] and b[-1][2] > a[-1][2]
    assert abs(closed[-1][1][-1][1]) < abs(opened[-1][1][-1][1])
    assert closed[-1][1][-1][0] < closed[0][1][-1][0]


def test_solid_box_corners_count_even_where_an_ellipsoid_would_miss():
    axes = _palm().axes
    finger = contacts.colabone_solid("finger", (.1, .09, .085), axes, (.02, .02, .046))
    cube = contacts.colabone_solid("box", (0, 0, 0), axes, (.2,)*3)
    sphere = contacts.colabone_solid("ball", (0, 0, 0), axes, (.2,)*3)
    assert cube.nearby(finger.point, finger.radius)
    assert finger.correction(cube)
    assert finger.correction(sphere) is None
    assert finger.extent((0, 0, 1)) == pytest.approx(.023)
    assert finger.extent((1, 0, 0)) == pytest.approx(.01)
    assert not cube.nearby((0, 0, .2), .01)


def test_slender_rod_fits_between_opposed_fingers():
    axes = _palm().axes
    rod = contacts.colabone_solid("rod", (0, 0, 0), axes, (.026, .026, .33))
    for sign in (1, -1):
        finger = contacts.colabone_solid("finger", (.018*sign, .018*sign, .042), axes,
                                         (.02, .02, .05))
        assert finger.correction(rod) is None
        finger.point = (.012*sign, .012*sign, .042)
        assert finger.correction(rod)
