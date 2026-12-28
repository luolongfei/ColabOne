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
    """Oriented box or ellipsoid matching the mesh, with half-axes in world space."""
    def __init__(self, point, axes, half, box=False, capsule=False):
        self.point = tuple(point)
        self.axes = tuple(tuple(axis) for axis in axes)
        self.half = half
        self.box = box
        self.capsule = capsule
        self.radius = math.hypot(*half) if box or capsule else max(half)

    def nearby(self, point, radius):
        x, y, z = self.point
        dx, dy, dz = x-point[0], y-point[1], z-point[2]
        if dx*dx + dy*dy + dz*dz > (self.radius+radius)**2:
            return False
        for axis, length in zip(self.axes, self.half):
            if abs(axis[0]*dx + axis[1]*dy + axis[2]*dz) > length + radius:
                return False
        return True

    def extent(self, direction):
        if self.capsule:
            x, y, z = (abs(_dot(axis, direction))*length
                       for axis, length in zip(self.axes, self.half))
            return math.hypot(x, y, .4*z) + .6*z
        if self.box:
            return sum(abs(_dot(axis, direction))*length
                       for axis, length in zip(self.axes, self.half))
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
        # A slender stem or handle can fit between opposing fingers even
        # when neither of its two transverse axes is the contact normal.
        if other.half[2] > 2*max(other.half[:2]):
            axis = other.axes[2]
            along = _dot(delta, axis)
            radial = tuple(x-along*y for x, y in zip(delta, axis))
            distance = math.hypot(*radial)
            if distance > .00001:
                axes += (tuple(x/distance for x in radial),)
        if previous:
            axes += (previous,)
        best, cost = None, math.inf
        for axis in axes:
            distance = _dot(delta, axis)
            overlap = self.extent(axis) + other.extent(axis) - abs(distance)
            if overlap < .000001:
                return None
            normal = axis if distance >= 0 else tuple(-v for v in axis)
            # For crossing trajectories don't snap the supporting hand through the
            # other palm when two candidate planes swap their relative depth.
            score = overlap + (.04 * (1 - _dot(previous, normal)) if previous else 0)
            if score < cost:
                best, cost = (normal, overlap), score
        return best

# Local hand coordinates in metres. +X points towards the fingertips,
# +Z is the palm normal. side is the thumb side when the palm faces up.
_COLABONE_FINGERS = (
    ("Index",  .029, .013, .076, .0091,  .113),
    ("Middle", .009, .015, .082, .0094,  .028),
    ("Ring",  -.011, .012, .077, .0090, -.046),
    ("Little",-.029, .006, .063, .0080, -.157),
)


def colabone_fingers(side, curl):
    """Return finger centre lines and radii, including the opposable thumb."""
    for name, across, start, length, radius, spread in _COLABONE_FINGERS:
        point = (start, side * across, 0)
        joints = [point]
        roll = spread * (1 - .84*curl)
        for fraction, angle in zip((.451, .308, .241), (.72, 2.04, 2.87)):
            bend = angle * curl
            step = length * fraction
            point = (point[0] + step*math.cos(bend)*math.cos(roll),
                     point[1] + side*step*math.cos(bend)*math.sin(roll),
                     point[2] + step*math.sin(bend))
            joints.append(point)
        yield name, joints, radius
    # Opposition comes from the base. Do not curl the thumb into the same
    # plane as the index finger or drive it through the centre of a handle.
    yield "Thumb", [
        (-.046, side*.024, .001),
        (-.032-.010*curl, side*(.046-.012*curl), .004+.025*curl),
        (-.012-.032*curl, side*(.058-.037*curl), .007+.052*curl),
        (.006-.035*curl, side*(.064-.058*curl), .008+.060*curl),
    ], .0105


def colabone_solid(shape, point, axes, size):
    """Size is full width. A box needs all eight corners, even when rotated."""
    return ColabOneContact(point, axes, tuple(x*.5 for x in size), box=shape == "box",
                            capsule=shape == "finger")
