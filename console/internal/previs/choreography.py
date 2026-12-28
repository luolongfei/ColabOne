"""Animate an already validated per-frame timeline using Blender's scene API."""
from mathutils import Euler, Matrix


def radians(rotation):
    return tuple(math.radians(x) for x in rotation)


def animate_actor(player, spec):
    (_, origin, yaw, right, left, rfoot, lfoot, lean, nod, turn, twist,
     crouch, rgrip, lgrip) = spec
    origin = Vector(origin)
    key(player.base, "location", origin)
    key(player.base, "rotation_euler", radians((0, 0, yaw)))
    inverse = Matrix.Rotation(math.radians(-yaw), 3, "Z")
    def local(point):
        return inverse @ (Vector(point) - origin) / player.size

    hip = Vector((-.36*crouch, 0, .929-crouch))
    torso = radians((0, lean, twist))
    orient = Euler(torso).to_matrix()
    up = orient @ Vector((0, 0, 1))
    key(player.hip, "location", hip)
    key(player.body, "location", hip)
    key(player.body, "rotation_euler", torso)
    key(player.head, "location", hip + .615*up)
    key(player.head, "rotation_euler", radians((0, nod+.22*lean, twist+turn)))
    for side, (thigh, shin, knee, shoe, arm, sleeve, elbow, palm, thumb, shadow) in player.limbs.items():
        foot, hand, grip = (rfoot, right, rgrip) if side == -1 else (lfoot, left, lgrip)
        sole = local(foot) if foot else Vector((side*.094, side*.106, 0))
        ankle = sole + Vector((0, 0, .082))
        upper = hip + Vector((0, side*.102, 0))
        mid = joint(upper, ankle, .431, .425, Vector((1, 0, .04)))
        segment(thigh, upper, mid)
        segment(shin, mid, ankle)
        key(knee, "location", mid)
        key(shoe, "location", sole + Vector((.053, 0, .056)))
        key(shadow, "location", (sole.x+.053, sole.y, -origin.z/player.size+.004))
        key(shadow, "scale", (1, 1, 1) if sole.z*player.size+origin.z < .022 else (0, 0, 0))

        shoulder = hip + orient @ Vector((0, side*.194, .47))
        target = local(hand) if hand else shoulder + Vector((.08, side*.055, -.56+.29*crouch))
        grip = grip if hand else 0
        bend = joint(shoulder, target, .321, .303, Vector((-.5, side*.29, -1)))
        segment(arm, shoulder, bend)
        segment(sleeve, bend, target)
        key(elbow, "location", bend)
        pose(palm, target, 1.23*(1-grip))
        pose(thumb, target+Vector((.013, side*.041, .022*grip)), 1.23*(1-grip))


try:
    timeline = colabone_timeline(plan)
except ColabOneTimelineError as exc:
    (root / "invalid.txt").write_text(f"{exc.line} {exc.detail}", encoding="utf-8")
    raise

# Store a non-executing copy alongside the baked keyframes for inspection.
bpy.data.texts.new("Shot.txt").write(plan["script"])
players = {i: Mannequin(i) for i in range(1, n+1)}
props = {}
for frame, (cast, shapes, view) in enumerate(timeline, 1):
    for i, spec in cast.items():
        animate_actor(players[i], spec)
    for name, (kind, data) in shapes.items():
        color = data[3] if kind == "rod" else data[2]
        if name not in props:
            props[name] = mesh(name, (1, 1, 1), material(name, color), box=kind == "box")
        item = props[name]
        if kind == "rod":
            start, end, diameter, _ = data
            axis = Vector(end) - Vector(start)
            item.rotation_mode = "QUATERNION"
            key(item, "location", (Vector(start)+Vector(end))*.5)
            key(item, "scale", (diameter, diameter, axis.length))
            key(item, "rotation_quaternion", axis.to_track_quat("Z", "Y"))
        else:
            center, size, _, angles = data
            key(item, "location", center)
            key(item, "scale", size)
            key(item, "rotation_euler", radians(angles))
    eye, target, lens, roll = view
    orient = (Vector(target)-Vector(eye)).to_track_quat("-Z", "Y").to_matrix()
    orient = orient @ Matrix.Rotation(math.radians(roll), 3, "Z")
    cam.rotation_mode = "QUATERNION"
    key(cam, "location", eye)
    key(cam, "rotation_quaternion", orient.to_quaternion())
    key(cam.data, "lens", lens)
finish()
