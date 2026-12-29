"""Check the final posed meshes, independently of the animation solver."""

from math import hypot


def colabone_convex_contains(point, center, vertices, faces):
    """Test a point against the supporting planes of a closed convex primitive."""
    # The generated meshes have planar faces and an interior origin. At a rim
    # the nearest triangle's normal alone can give the wrong sign. Every face
    # must put the point on the same side as the origin, even after a reflection.
    valid = False
    for face in faces:
        a, b, c = (vertices[i] for i in face[:3])
        ux, uy, uz = b[0]-a[0], b[1]-a[1], b[2]-a[2]
        vx, vy, vz = c[0]-a[0], c[1]-a[1], c[2]-a[2]
        x, y, z = uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx
        length = hypot(x, y, z)
        if not length:
            continue
        valid = True
        reference = x*(center[0]-a[0]) + y*(center[1]-a[1]) + z*(center[2]-a[2])
        distance = x*(point[0]-a[0]) + y*(point[1]-a[1]) + z*(point[2]-a[2])
        if reference*distance <= 0 or abs(distance) <= .00001*length:
            return False
    return valid


def colabone_check_pair(hand, part, other_hand, other):
    # Overlapping knuckles join the links of a finger. Tips and middle
    # segments, however, must stay clear of the other fingers and sleeve.
    if hand != other_hand:
        return True
    a, _, i = part.partition(" ")
    b, _, j = other.partition(" ")
    if other in ("Upper arm", "Forearm", "Elbow", "Wrist"):
        return i.isdecimal() and part != "Thumb 1"
    return i in ("2", "3") and j in ("2", "3") and a != b


def colabone_verify_touch(meshes, fingers, items, at, source, target):
    """Find a visible contact on the palm or fingers, excluding the sleeve."""
    owner = "%d:%d" % source
    if isinstance(target, str):
        targets = [items[target]]
        label = target
    else:
        targets = fingers.get("%d:%d" % target, ())
        label = "Actor%d.%s" % (target[0], "Right" if target[1] < 0 else "Left")
    first, second = meshes(fingers.get(owner, ())), meshes(targets)
    if first and second:
        # Both directions cover a flat prop meeting a small fingertip and
        # a thin stem contacting the middle of a large palm triangle.
        for (points, _), (_, tree) in ((first, second), (second, first)):
            if any(tree.find_nearest(point, .005)[0] is not None for point in points):
                return None
    return {"actor": source[0], "side": source[1], "frame": at, "other": label, "miss": True}


def colabone_mesh_conflict(scene, checks=(), items=None):
    """Return the first visible-scale penetration, with one-based frame IDs."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    objects = [o for o in scene.objects if o.type == "MESH"]
    names = {o: o.name.partition(".")[0] for o in objects}
    groups = {o: o.get("hand") for o in objects}
    hands = [o for o in objects if groups[o] and
             (o.get("finger") or names[o] in ("Wrist", "Palm", "Knuckles"))]
    required, fingers = {}, {}
    for frame, source, target in checks:
        required.setdefault(frame, []).append((source, target))
    if not hands and not required:
        return None
    for item in hands:
        if names[item] != "Wrist":
            fingers.setdefault(groups[item], []).append(item)
    # Preserve the order of same-arm checks, e.g. fingertip against wrist.
    pairs = [(x, y) for x in hands for y in objects
             if x != y and (y not in hands or groups[x] == groups[y] or x.name < y.name)
             and colabone_check_pair(groups[x], names[x], groups[y], names[y])]
    geometry = {o: ([v.co.copy() for v in o.data.vertices],
                    [f.vertices[:] for f in o.data.polygons]) for o in objects}

    def surfaces(parts):
        points, polygons = [], []
        for obj in parts:
            if obj not in bounds:
                continue
            vs, fs = geometry[obj]
            start = len(points)
            matrix = obj.matrix_world
            points.extend(matrix @ v for v in vs)
            polygons.extend(tuple(start + i for i in face) for face in fs)
        if points:
            return points, BVHTree.FromPolygons(points, polygons)

    def solid(o):
        if o not in trees:
            vertices, faces = geometry[o]
            matrix = o.matrix_world.copy()
            # Shrink each local half-extent by at most a quarter millimetre.
            # A flat palm resting exactly on a box is intentional.
            for column, size in zip(matrix.col, o.dimensions):
                if size > 0:
                    column *= 1 - min(.02, .0005 / size)
            points = [matrix @ v for v in vertices]
            solids[o] = (points, faces)
            trees[o] = BVHTree.FromPolygons(points, faces)
        return trees[o]

    def inside(point, target):
        # Surface overlap misses complete enclosure. Use the same transformed,
        # shrunken vertices as the BVH and reject distant centers cheaply.
        if any(c < lo or c > hi for c, (lo, hi) in zip(point, bounds[target])):
            return False
        return colabone_convex_contains(point, target.matrix_world.translation, *solids[target])

    for frame in range(1, scene.frame_end + 1):
        scene.frame_set(frame)
        trees, solids, bounds = {}, {}, {}
        for obj in objects:
            # Zero-length rods are used to reveal a mark progressively. A
            # collapsed mesh has no volume and cannot enclose a finger.
            if min(obj.dimensions) < 1e-7:
                continue
            matrix = obj.matrix_world
            corners = [matrix @ Vector(v) for v in obj.bound_box]
            bounds[obj] = tuple((min(axis), max(axis)) for axis in zip(*corners))
        for x, y in pairs:
            if x not in bounds or y not in bounds:
                continue
            if any(a >= d or c >= b for (a, b), (c, d) in zip(bounds[x], bounds[y])):
                continue
            first, second = solid(x), solid(y)
            if (first.overlap(second) or inside(x.matrix_world.translation, y)
                    or inside(y.matrix_world.translation, x)):
                actor, side = map(int, groups[x].split(":"))
                return {"frame": frame, "actor": actor, "side": side,
                        "part": names[x], "other": y.name[:40]}
        for source, target in required.get(frame, ()):
            missed = colabone_verify_touch(surfaces, fingers, items, frame, source, target)
            if missed:
                return missed
    return None
