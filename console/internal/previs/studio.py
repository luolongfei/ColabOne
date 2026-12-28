"""Blender background entry point. Only plan.json from the native renderer is read."""
import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

root = Path(__file__).parent
plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
render = scene.render
render.engine = "BLENDER_WORKBENCH"
render.resolution_x, render.resolution_y = (360, 640) if plan["portrait"] else (640, 360)
render.resolution_percentage = 100
render.fps = 24
scene.frame_end = plan["seconds"] * render.fps
scene.display.render_aa = "8"
shade = scene.display.shading
shade.light = "STUDIO"
shade.color_type = "MATERIAL"
shade.show_cavity = True
shade.cavity_type = "WORLD"
shade.show_specular_highlight = False
if hasattr(render.image_settings, "media_type"):
    render.image_settings.media_type = "VIDEO"
render.image_settings.file_format = "FFMPEG"
render.ffmpeg.format = "MPEG4"
render.ffmpeg.codec = "H264"
render.ffmpeg.constant_rate_factor = "HIGH"
render.ffmpeg.ffmpeg_preset = "REALTIME"
render.ffmpeg.audio_codec = "NONE"
render.filepath = "//preview.mp4"
n = plan["count"]
a, b = plan["start"] / 100, plan["end"] / 100
def ease(t, start, end):
    u = min(1, max(0, (t - start) / (end - start)))
    return u * u * (3 - 2 * u)


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    return mat


white = material("Chalk", (.84, .84, .81))
stone = material("Stone", (.57, .58, .60))
floor = material("Floor", (.45, .46, .46))
gray = material("Pewter", (.28, .31, .34))
shadow = material("Contact", (.21, .23, .24))
accent = material("Prop", (.76, .035, .014))
ribbon = material("Trim", (.96, .78, .48))
slots = plan.get("actorSlots") or list(range(1, n+1))


def group(name):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.empty_display_size = .035
    return obj


def mesh(name, size, mat, pos=(0, 0, 0), parent=None, box=False):
    if box:
        bpy.ops.mesh.primitive_cube_add(size=1)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=.5)
    obj = bpy.context.object
    obj.name = name
    obj["size"] = size
    obj.parent = parent
    obj.location = pos
    for vertex in obj.data.vertices:
        for i in range(3):
            vertex.co[i] *= size[i]
    if not box:
        for face in obj.data.polygons:
            face.use_smooth = True
    obj.data.materials.append(mat)
    return obj


def block(name, pos, size, mat, parent=None):
    return mesh(name, size, mat, pos, parent, box=True)


def key(obj, prop, value):
    setattr(obj, prop, value)
    obj.keyframe_insert(prop, frame=frame)


def pose(obj, pos, tilt=0):
    key(obj, "location", pos)
    key(obj, "rotation_euler", (0, tilt, 0))


def segment(obj, p, q):
    axis = q - p
    key(obj, "location", (p + q) / 2)
    obj.rotation_mode = "QUATERNION"
    key(obj, "rotation_quaternion", axis.to_track_quat("Z", "Y"))
    key(obj, "scale", (1, 1, axis.length + .065))


def joint(p, q, upper, lower, pole):
    delta = q - p
    # Both folded and out-of-reach goals have a finite closest two-link pose.
    d = min(upper + lower, max(abs(upper - lower), delta.length))
    axis = delta.normalized() if delta.length > .00001 else Vector((0, 0, -1))
    bend = pole - axis * pole.dot(axis)
    bend = bend.normalized() if bend.length > .00001 else axis.orthogonal().normalized()
    projection = (upper * upper - lower * lower + d * d) / (2 * d)
    return p + axis * projection + bend * math.sqrt(max(0, upper * upper - projection**2))


# Neutral landmarks make camera parallax, foot sliding and screen direction visible.
block("Ground", (0, 1, -.06), (36, 36, .12), floor)
for i in range(-12, 13):
    block("Joint", (i * .85, 0, .0005), (.004, 18, .001), stone)
    block("Joint", (0, .85 * i, .0005), (24, .004, .001), stone)


class Mannequin:
    def __init__(self, i, d=1):
        self.i = i
        self.d = d
        slot = slots[i-1]
        self.hands = []
        self.gloves = {}
        self.anatomy = []
        rgb = colabone_actor_rgb(slot)
        mat = material("Actor %02d suit" % slot, rgb)
        skin = material("Actor %02d face and hands" % slot, tuple(.16+.84*c for c in rgb))
        self.size = (1, .942, 1.025, .973)[(slot-1)%4]
        self.base = group("Actor %02d" % i)
        self.base.scale = (self.size,)*3
        def part(name, size, pos=(0, 0, 0), m=mat, parent=self.base):
            obj = mesh(name, size, m, pos, parent)
            if name not in ("Upper arm", "Forearm", "Elbow", "Footprint"):
                self.anatomy.append((obj, size))
            return obj
        self.hip = part("Pelvis", (.26, .35, .25))
        self.body = group("Torso")
        self.body.parent = self.base
        part("Waist", (.273, .37, .53), (0, 0, .195), parent=self.body)
        part("Chest", (.29, .42, .385), (0, 0, .37), parent=self.body)
        part("Shoulders", (.225, .472, .164), (0, 0, .471), parent=self.body)
        part("Neck", (.12, .134, .185), (0, 0, .565), skin, self.body)
        self.head = group("Gaze")
        self.head.parent = self.base
        part("Skull", (.214, .179, .249), (.002*d, 0, .077), skin, self.head)
        part("Jaw", (.143, .144, .145), (.045*d, 0, .031), skin, self.head)
        part("Nose", (.043, .034, .054), (.11*d, 0, .068), skin, self.head)
        part("Ear", (.034, .026, .056), (-.016*d, -.084, .066), skin, self.head)
        part("Crown", (.219, .188, .135), (-.019*d, 0, .15), mat, self.head)
        if slot % 2 == 0:
            part("Tie", (.115, .11, .11), (-.119*d, 0, .109), mat, self.head)
        self.limbs = {}
        for side in (-1, 1):
            self.limbs[side] = (
                part("Thigh", (.165, .16, 1)), part("Shin", (.119, .123, 1)),
                part("Knee", (.123, .123, .13)), part("Shoe", (.268, .113, .112), m=mat),
                part("Upper arm", (.14, .137, 1)), part("Forearm", (.106, .113, 1)),
                part("Elbow", (.11, .11, .11)),
                part("Footprint", (.318, .145, .009), m=shadow),
            )

            self.gloves[side] = {}
            hand_id = "%d:%d" % (i, side)
            for limb in self.limbs[side][4:7]:
                limb["hand"] = hand_id
            for name, _, _ in colabone_hand_parts(side, 0):
                item = mesh(name, (1, 1, 1), skin, parent=self.base)
                item["hand"] = hand_id
                if " " in name:
                    item["finger"] = name.split()[0]
                    # Round the knuckle ends but keep the shaft full enough
                    # that a flexed finger reads as one continuous silhouette.
                    for vertex in item.data.vertices:
                        z = vertex.co.z
                        vertex.co.z = z*.4 + math.copysign(.3, z)
                item.rotation_mode = "QUATERNION"
                self.gloves[side][name] = item


def colabone_hand_parts(side, curl):
    """The render and the contact solver consume the same solids."""
    identity = Matrix.Identity(3)
    yield "Wrist", Vector((-.067, 0, 0)), (identity, (.057, .064, .042))
    yield "Palm", Vector((-.028, 0, 0)), (identity, (.102, .085, .042))
    yield "Knuckles", Vector((.003, 0, 0)), (identity, (.048, .086, .031))
    for name, joints, radius in colabone_fingers(side, curl):
        for j, (p, q) in enumerate(zip(joints, joints[1:])):
            p, q = Vector(p), Vector(q)
            axis = q - p
            width = radius * (2.22 - j*.18)
            size = (width, width, axis.length + radius*1.56)
            rotation = axis.to_track_quat("Z", "Y").to_matrix()
            yield f"{name} {j+1}", (p+q)*.5, (rotation, size)


def colabone_rotation(obj):
    if obj.rotation_mode == "QUATERNION":
        return obj.rotation_quaternion.to_matrix()
    return obj.rotation_euler.to_matrix()


def colabone_obstacle(item, kind, parent=None):
    pos = item.location.copy()
    if item.parent and parent is not None:
        pos += parent
    size = [x*y for x, y in zip(item.get("size", (1, 1, 1)), item.scale)]
    shape = colabone_solid(kind, pos, colabone_rotation(item).col, size)
    shape.rod = kind == "rod"
    return shape


def colabone_anatomy(player):
    # Read the just-keyed local transforms. matrix_world is not guaranteed
    # current until Blender evaluates the whole dependency graph.
    base = colabone_rotation(player.base)
    for item, size in player.anatomy:
        pos, axes = item.location.copy(), colabone_rotation(item)
        if item.parent != player.base:
            parent = colabone_rotation(item.parent)
            pos = item.parent.location + parent @ pos
            axes = parent @ axes
        world = player.base.location + base @ (pos*player.size)
        yield colabone_solid("ball", world, (base @ axes).col,
                             tuple(x*y*player.size for x, y in zip(size, item.scale)))


def colabone_basis(forward, normal):
    across = normal.cross(forward)
    if across.length < .0001:
        across = forward.orthogonal()
    across.normalize()
    return Matrix((forward, across, forward.cross(across))).transposed()


class ColabOneHand:
    """Orient a hand from the forearm, then move all five fingers as one unit."""
    def __init__(self, player, side, shoulder, target, grip, curl=None):
        self.player, self.side, self.shoulder = player, side, shoulder
        self.sign = side*player.d
        self.base = colabone_rotation(player.base)
        self.pole = colabone_rotation(player.body) @ Vector((-player.d*.5, side*.42, -1))
        self.point = player.base.location + self.base @ (target*player.size)
        self.grip = grip
        self.curl = curl
        self.offset = Vector()
        self.attachment = 0
        self.radius = .128*player.size

    def placement(self, props):
        # A hanging hand follows the forearm with its palm towards the thigh.
        # A carrying hand stays level even if the actor leans or walks.
        player = self.player
        facing = Vector((player.d, 0, 0))
        target = self.local()
        mid = joint(self.shoulder, target, .321, .365, self.pole)
        aim = (target-mid).normalized()
        loose = (aim*.74 + Vector((.06*player.d, 0, -.26))).normalized()
        carry = (facing + Vector((aim.x, aim.y, 0))*.46).normalized()
        forward = loose.lerp(carry, self.grip)
        if forward.length < .0001:
            forward = facing
        normal = Vector((0, -self.side*(1-self.grip), self.grip))
        rotation = self.base @ colabone_basis(forward.normalized(), normal)
        curl = .24*(1-self.grip)
        # A slender rod close to the scripted palm centre is a handle. Align
        # finger rows along it, then seat it in the hollow opposing the thumb.
        # Ignore short decoration, trim and rods merely passing in the distance.
        handles = []
        for obj in props:
            if not obj.rod or not (.004 <= obj.half[0] <= .020 and obj.half[2] >= .055):
                continue
            axis = Vector(obj.axes[2])
            point = Vector(obj.point)
            along = (self.point-point).dot(axis)
            anchor = point + axis*along
            distance = (self.point-anchor).length
            if abs(along) < obj.half[2]-.014 and distance < .055:
                handles.append((distance, obj.half[0], anchor, axis))
        if handles and self.curl != 0:
            distance, radius, anchor, axis = min(handles, key=lambda h:h[0])
            if axis.z < 0:
                axis.negate()
            across = axis*self.sign
            finger = self.base @ carry
            finger -= across*finger.dot(across)
            if finger.length > .12:
                finger.normalize()
                grip = Matrix((finger, across, finger.cross(across))).transposed()
                weight = 1-ease(distance, .024, .055)
                if self.curl is not None:
                    weight *= ease(self.curl, 0, .6)
                self.attachment = weight
                rotation = rotation.lerp(grip, weight)
                self.point = self.point.lerp(anchor - grip.col[2]*(radius+.021*player.size)
                                             + grip.col[0]*(.006*player.size), weight)
                curl += (.86-curl)*weight
        self.rotation = rotation
        self.parts = {}
        for name, local, (axes, size) in colabone_hand_parts(
                self.sign, curl if self.curl is None else self.curl):
            pos = self.point + rotation @ (local*player.size)
            shape = "finger" if " " in name else "ball"
            self.parts[name] = colabone_solid(shape, pos, (rotation @ axes).col,
                                               tuple(x*player.size for x in size))

    def local(self):
        return self.base.transposed() @ (self.point-self.player.base.location) / self.player.size

    def solve(self):
        wrist = self.local() - self.base.transposed() @ self.rotation.col[0] * .067
        mid = joint(self.shoulder, wrist, .321, .303, self.pole)
        return wrist, mid

    def arm(self):
        wrist, mid = self.solve()
        player = self.player
        for a, b, u, v in ((self.shoulder, mid, .14, .137), (mid, wrist, .106, .113)):
            center = player.base.location + self.base @ ((a+b)*(.5*player.size))
            axis = b-a
            basis = self.base @ axis.to_track_quat("Z", "Y").to_matrix()
            yield colabone_solid("ball", center, basis.col,
                                  tuple(x*player.size for x in (u, v, axis.length+.065)))
        center = player.base.location + self.base @ (mid*player.size)
        yield colabone_solid("ball", center, self.base.col, (.11*player.size,)*3)

    def move(self, step):
        self.offset += step
        self.point += step
        for part in self.parts.values():
            part.point = tuple(Vector(part.point) + step)

    def collision(self, shape, previous):
        if not shape.nearby(self.point, self.radius):
            return None
        best = None
        for part in self.parts.values():
            if shape.nearby(part.point, part.radius):
                hit = part.correction(shape, previous)
                if hit and (not best or hit[1] > best[1]):
                    best = hit
        return best

    def bake(self):
        arm, sleeve, elbow = self.player.limbs[self.side][4:7]
        wrist, mid = self.solve()
        segment(arm, self.shoulder, mid)
        segment(sleeve, mid, wrist)
        key(elbow, "location", mid)
        for name, part in self.parts.items():
            obj = self.player.gloves[self.side][name]
            position = self.base.transposed() @ (Vector(part.point)-self.player.base.location)
            orient = self.base.transposed() @ Matrix(part.axes).transposed()
            quat = orient.to_quaternion()
            if obj.rotation_quaternion.dot(quat) < 0:
                quat.negate()
            key(obj, "location", position/self.player.size)
            key(obj, "rotation_quaternion", quat)
            key(obj, "scale", tuple(2*x/self.player.size for x in part.half))


def pose_arms(players, props):
    fixed = list(props)
    hands = []
    for player in players:
        fixed.extend(colabone_anatomy(player))
        hands.extend(player.hands)
        player.hands.clear()
    for i, hand in enumerate(hands):
        hand.placement(props)
        # Warm-start constrained trajectories, avoiding a sudden flip when
        # two escape planes exchange order during a sustained contact.
        if i in _previous_offsets:
            # A firmly seated handle already supplies a stable contact frame.
            hand.move(_previous_offsets[i]*(.72*(1-hand.attachment)))

    contacts = {}
    for _ in range(12):
        changed = False
        arms = [list(hand.arm()) for hand in hands]
        for i, hand in enumerate(hands):
            obstacles = fixed + [part for j, arm in enumerate(arms) if i != j for part in arm]
            for k, shape in enumerate(obstacles):
                token = (i, "obstacle", k)
                hit = hand.collision(shape, _previous_contacts.get(token))
                if hit:
                    direction, depth = hit
                    contacts[token] = direction
                    hand.move(Vector(direction)*(depth+.0002))
                    changed = True
            for j, other in enumerate(hands[:i]):
                if (hand.point-other.point).length > hand.radius + other.radius:
                    continue
                token = (i, "hand", j)
                best = None
                for part in other.parts.values():
                    hit = hand.collision(part, _previous_contacts.get(token))
                    if hit and (not best or hit[1] > best[1]):
                        best = hit
                if best:
                    direction, depth = best
                    contacts[token] = direction
                    step = Vector(direction)*(.5*depth+.0001)
                    hand.move(step)
                    other.move(-step)
                    changed = True
        if not changed:
            break
    _previous_contacts.clear()
    _previous_contacts.update(contacts)
    for i, hand in enumerate(hands):
        _previous_offsets[i] = hand.offset
        hand.bake()


_previous_contacts = {}
_previous_offsets = {}



bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.sensor_fit = "VERTICAL"
cam.data.sensor_height = 32
cam.data.lens = 48
ratio = render.resolution_x/render.resolution_y
for name, t in (("Start",0), ("Contact",a), ("Release",b), ("Settle",1)):
    scene.timeline_markers.new(name,frame=1+round(t*(scene.frame_end-1)))


def finish(checks=(), items=None):
    problem = colabone_mesh_conflict(scene, checks, items)
    if problem:
        (root / "contact.json").write_text(json.dumps(problem), encoding="utf-8")
        raise ValueError("Unresolved hand contact")
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=="VIEW_3D":
                area.spaces.active.region_3d.view_perspective="CAMERA"
                area.spaces.active.shading.color_type="MATERIAL"
    bpy.ops.wm.save_as_mainfile(filepath=str(root/"scene.blend"),compress=True)
    render.filepath = str(root / "preview.mp4")
    bpy.ops.render.render(animation=True)
