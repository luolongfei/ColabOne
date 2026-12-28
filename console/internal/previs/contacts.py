"""Geometry shared by scripted and preset previews. All distances are in metres."""
import colorsys
import math

# Linear RGB in Workbench. Keep red for objects and charcoal for scenery.
_COLABONE_CAST = (
    (.035, .34, .98), (.98, .48, .035), (.035, .76, .35), (.61, .14, .92),
    (.03, .70, .86), (.98, .16, .44), (.56, .84, .06), (.36, .20, .67),
)


def colabone_actor_rgb(slot):
    if 1 <= slot <= len(_COLABONE_CAST):
        return _COLABONE_CAST[slot - 1]
    # Do not wrap back to a principal's colour in a larger project.
    return colorsys.hsv_to_rgb((slot * .61803398875) % 1, .77, .9)


def _dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


class ColabOneContact:
    """Oriented ellipsoid matching the mesh, with half-axes in world space."""
    def __init__(self, point, axes, half):
        self.point = tuple(point)
        self.axes = tuple(tuple(axis) for axis in axes)
        self.half = half
        self.radius = max(half)

    def extent(self, direction):
        return math.sqrt(sum((_dot(axis, direction) * length)**2
                             for axis, length in zip(self.axes, self.half)))

    def correction(self, other, previous=None):
        """Find a separating plane, keeping the side of an existing contact."""
        delta = tuple(x-y for x, y in zip(self.point, other.point))
        if _dot(delta, delta) >= (self.radius+other.radius)**2:
            return None
        length = math.sqrt(_dot(delta, delta))
        axes = self.axes + other.axes
        if length > .00001:
            axes += (tuple(x/length for x in delta),)
        if previous:
            axes += (previous,)
        best, cost = None, math.inf
        for axis in axes:
            distance = _dot(delta, axis)
            overlap = self.extent(axis) + other.extent(axis) - abs(distance)
            if overlap < .0001:
                return None
            normal = axis if distance >= 0 else tuple(-v for v in axis)
            # For crossing trajectories don't snap the supporting hand through the
            # other palm when two candidate planes swap their relative depth.
            score = overlap + (.04 * (1 - _dot(previous, normal)) if previous else 0)
            if score < cost:
                best, cost = (normal, overlap), score
        return best
