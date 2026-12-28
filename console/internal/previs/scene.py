"""Blender background entry point. Only plan.json from the native renderer is read."""
import json
import math
from pathlib import Path

import bpy
from mathutils import Vector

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
action = plan["action"]
n = plan["count"]
sign = 1 if plan["side"] == "left" else -1
a, b = plan["start"] / 100, plan["end"] / 100
gap = plan["gap"] / 100
travel = plan["travel"] / 100
camera = plan["camera"]
move = plan["move"] / 100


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
coats = [gray, material("Linen", (.72, .64, .55)), stone, material("Slate", (.16, .20, .24))]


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
    d = max(.001, delta.length)
    axis = delta / d
    bend = (pole - axis * pole.dot(axis)).normalized()
    projection = (upper * upper - lower * lower + d * d) / (2 * d)
    return p + axis * projection + bend * math.sqrt(max(0, upper * upper - projection**2))


# Neutral landmarks make camera parallax, foot sliding and screen direction visible.
block("Ground", (0, 1, -.06), (36, 36, .12), floor)
for i in range(-12, 13):
    block("Joint", (i * .85, 0, .0005), (.004, 18, .001), stone)
    block("Joint", (0, .85 * i, .0005), (24, .004, .001), stone)
setting = plan["setting"]
block("Backdrop", (0, 5, 3.5), (40, .14, 8), white)
if setting == "hall":
    block("Sill", (0, 4.7, .68), (32, .38, .09), stone)
    block("Base", (0, 4.8, .32), (32, .24, .64), stone)
    for i in range(-12, 13):
        block("Window", (i * 1.25 + .47, 4.77, 3.3), (.065, .16, 5.25), stone)
    for x in (-2.55, 2.55):
        block("Pier", (x, 3.36, 3), (.28, .48, 6), stone)
        block("Seat", (x, 1.7, .41), (2.95, .54, .09), stone)
        block("Backrest", (x, 1.92, .69), (2.95, .1, .31), stone)
        for offset in (-1.1, 1.1):
            block("Support", (x + offset, 1.7, .19), (.09, .44, .38), gray)
elif setting == "room":
    block("Door", (-1.4, 4.8, 1.22), (1.35, .16, 2.44), stone)
    block("Panel", (1.15, 4.8, 1.51), (2, .14, 1.2), stone)
    block("Baseboard", (0, 4.8, .05), (26, .2, .1), gray)
elif setting == "street":
    for i in range(-12, 13):
        block("Street", (1.2*i, 3.6, 0), (1.1, 1.4, 3 + (i % 4)), stone)
        block("Mark", (1.2*i, -1.3, .004), (.58, .076, .005), white)

prop = group("Prop")
width, depth, height = {
    "box": (.27, .18, .135), "parcel": (.24, .16, .14),
    "cup": (.095, .095, .145), "envelope": (.235, .103, .019), "phone": (.155, .078, .019)
}[plan["prop"]]
if action in ("handoff", "place", "draw"):
    if plan["prop"] == "cup":
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=width / 2, depth=height)
        cup = bpy.context.object
        cup.parent = prop
        cup.data.materials.append(accent)
    else:
        block("Object", (0, 0, 0), (width, depth, height), accent, prop)
    if plan["prop"] == "box":
        block("Lid", (0, 0, height * .36), (width + .008, depth + .008, .036), accent, prop)
        block("Tie", (0, 0, .002), (.024, depth + .012, height + .004), ribbon, prop)
        for side in (-1, 1):
            mesh("Bow", (.063, .027, .019), ribbon, (.027*side, 0, height / 2 + .01), prop)
if action == "place":
    block("Table", (sign*.28, -.24, .76), (.52, .50, .05), stone)
    block("Pedestal", (sign*.28, -.24, .365), (.075, .075, .73), gray)

lead = plan["lead"]
partner = plan["partner"]
extras = [i for i in range(1, n + 1) if i not in (lead, partner)]


def position(i, t):
    if i in extras:
        return Vector(((-1 if extras.index(i) == 0 else 1) * (gap/2 + .44), .69, 0))
    first = i == lead
    d = sign if first else -sign
    x = -d*gap/2 if n > 1 else 0
    y = 0
    if action == "place":
        x = sign * (-.22 if first else .83)
    elif action in ("walk", "cross"):
        path = ease(t, .05, .94)
        if action == "cross" and n > 1:
            x = d * (gap + travel) * (path - .5)
            y = -.32 if first else .32
        else:
            x += sign * travel * (path - .5)
            y = 0 if first else .22
    elif action in ("impact", "kick", "protect", "embrace"):
        contact = {"kick": .94, "impact": .54, "protect": .47, "embrace": .32}[action]
        dist = max(gap, contact) + travel
        approach = ease(t, .02, a)
        x = -d * (dist + (contact - dist)*approach) / 2
        if action in ("impact", "kick"):
            x += sign * (.10 if first else .52) * ease(t, a, min(.98, b + .19))
        elif action == "protect":
            x += sign*.24*ease(t, a, b)
            y = (-.12 if first else .12)*ease(t, a, b)
    elif action == "handoff":
        x -= d * travel * (1-ease(t, 0, a*.77)) / 2
    return Vector((x, y, 0))


def object_center(t):
    if action == "handoff":
        give, take = ease(t, a*.12, a*.87), ease(t, b+.06*(1-b), .99)
        start_x = position(lead, t).x + sign*.32
        end_x = position(partner, t).x - sign*.31
        x = start_x*(1-give) + end_x*take
        z = 1.055 + .134*give - .107*take + .026*math.sin(math.pi*(give+take))
    elif action == "place":
        place = ease(t, .08, a)
        x = position(lead, t).x + sign*(.28+.18*place)
        z = 1.07 + (.785+height/2-1.07)*place
    else:
        draw = ease(t, a, b)
        x = position(lead, t).x + sign*(.105 + .36*draw)
        z = .91 + .28*draw
    return Vector((x, -.212, z))


class Actor:
    def __init__(self, i):
        self.i = i
        self.d = sign if i == lead or action == "walk" else -sign
        d = self.d
        mat = coats[i-1]
        self.size = (1, .942, 1.025, .973)[i-1]
        self.base = group("Actor %02d" % i)
        self.base.scale = (self.size,)*3
        def part(name, size, pos=(0, 0, 0), m=mat, parent=self.base):
            return mesh(name, size, m, pos, parent)
        self.hip = part("Pelvis", (.26, .35, .25))
        self.body = group("Torso")
        self.body.parent = self.base
        part("Waist", (.273, .37, .53), (0, 0, .195), parent=self.body)
        part("Chest", (.29, .42, .385), (0, 0, .37), parent=self.body)
        part("Shoulders", (.225, .472, .164), (0, 0, .471), parent=self.body)
        part("Neck", (.12, .134, .185), (0, 0, .565), white, self.body)
        self.head = group("Gaze")
        self.head.parent = self.base
        part("Skull", (.214, .179, .249), (.002*d, 0, .077), white, self.head)
        part("Jaw", (.143, .144, .145), (.045*d, 0, .031), white, self.head)
        part("Nose", (.043, .034, .054), (.11*d, 0, .068), white, self.head)
        part("Ear", (.034, .026, .056), (-.016*d, -.084, .066), white, self.head)
        part("Crown", (.219, .188, .135), (-.019*d, 0, .15), mat, self.head)
        if i % 2 == 0:
            part("Tie", (.115, .11, .11), (-.119*d, 0, .109), mat, self.head)
        self.limbs = {}
        for side in (-1, 1):
            self.limbs[side] = (
                part("Thigh", (.165, .16, 1)), part("Shin", (.119, .123, 1)),
                part("Knee", (.123, .123, .13)), part("Shoe", (.268, .113, .112), m=gray),
                part("Upper arm", (.14, .137, 1)), part("Forearm", (.106, .113, 1)),
                part("Elbow", (.11, .11, .11)), part("Palm", (.162, .083, .045), m=white),
                part("Thumb", (.076, .028, .028), m=white),
                part("Footprint", (.318, .145, .009), m=shadow),
            )

    def animate(self, t, center):
        i, d = self.i, self.d
        first = i == lead
        pos = position(i, t)
        key(self.base, "location", pos)
        contact = ease(t, .08, a)
        exit_ = ease(t, b, .94)
        effect = ease(t, a, b)
        active = i not in extras
        crouch = contact * (1 - exit_) if action == "dodge" and active else 0
        lean = .04 * math.sin(t*math.pi)
        look = 0
        hold = 0
        if active:
            if action == "handoff":
                hold = 1-exit_ if first else ease(t, .53*a, a)
                lean = .11*contact*(1-exit_)
                look = (.30 if first else .46)*ease(t, .03 if first else .14, a)*(1-.6*exit_ if first else 1)
            elif action in ("embrace", "protect"):
                hold = ease(t, .22*a, a)
                lean = .07*hold
            elif action in ("kick", "impact"):
                lean = (-.19 if first and action=="kick" else .18)*contact*(1-exit_) if first else -.32*effect*(1-exit_)
                hold = contact*(1-exit_) if first else effect*(1-exit_)
            elif action in ("place", "draw") and first:
                hold = 1-exit_ if action == "place" else ease(t, .1*a, a)
                lean = (.45 if action == "place" else .07)*contact*(1-exit_)
                look = .43*hold
        lean += .64*crouch
        hip = Vector((-d*.178*crouch, 0, .929-.385*crouch))
        key(self.hip, "location", hip)
        pose(self.body, hip, d*lean)
        up = Vector((d*math.sin(lean), 0, math.cos(lean)))
        key(self.head, "location", hip + .615*up)
        turn = -.94*ease(t, a, b)*d if action=="turn" and first else 0
        key(self.head, "rotation_euler", (0, d*(look+.22*lean), turn))
        for side, (thigh, shin, knee, shoe, arm, sleeve, elbow, palm, thumb, print_) in self.limbs.items():
            # Keep the planted foot in world space while the other leg swings.
            strides = max(2, math.ceil(max(travel+gap, 1.2)/.34))
            phase = t*strides/2 + (.5 if side==1 else 0)
            step = math.floor(phase)
            portion = phase - step
            def plant(k):
                u = ((k-(.5 if side==1 else 0))+.25)*2/strides
                return position(i, min(1,max(0,u)))
            previous, after = plant(step), plant(step+1)
            blend = ease(portion,.50,1)
            offset = (previous.lerp(after, blend) - pos)/self.size
            offset.x = min(.32, max(-.32, offset.x))
            lift = min(.092, (after-previous).length*.25)*math.sin(math.pi*blend)
            offset.z += lift
            if action == "kick" and first and side==-1:
                strike = ease(t, .17*a, a)*(1-effect)
                offset.x += sign*.77*strike
                offset.z += .72*strike
            ankle = Vector((side*d*.094,side*.106,.082))+offset
            upper = hip+Vector((0,side*.102,0))
            middle = joint(upper,ankle,.431,.425,Vector((d,0,.04)))
            segment(thigh,upper,middle)
            segment(shin,middle,ankle)
            key(knee,"location",middle)
            toe = ankle+Vector((.053*d,0,-.026))
            key(shoe,"location",toe)
            key(print_,"location",(toe.x,toe.y,.004))
            key(print_,"scale",(1,1,1) if offset.z<.022 else (0,0,0))
            shoulder = hip + .47*up + Vector((0,side*.194,0))
            free = shoulder + Vector((d*.08-offset.x*.74,side*.055,-.56+.29*crouch))
            grip = 0
            if side==-1 and active and (action=="handoff" or first and action in ("draw","place")):
                grip = hold
                target = (center-pos+Vector((-d*width*.29,0,-height/2-.021*self.size)))/self.size
                if action=="place":
                    target.z += .058
                    target.y -= .22
                free = free.lerp(target,grip)
                free.z -= .056*math.sin(grip*math.pi)
            elif action in ("embrace","protect","impact","kick") and active:
                reach = .51 if action in ("embrace","protect") else (.42 if action=="impact" and first else .25)
                free = free.lerp(shoulder+Vector((d*reach,side*.065,-.08+side*.04)),hold)
                grip = hold
            mid = joint(shoulder,free,.321,.303,Vector((-d*.5,side*.29,-1)))
            segment(arm,shoulder,mid)
            segment(sleeve,mid,free)
            key(elbow,"location",mid)
            pose(palm,free,d*1.23*(1-grip))
            pose(thumb,free+Vector((d*.013,-.041,.022*grip)),d*1.23*(1-grip))


players = [Actor(i) for i in range(1, n+1)]
bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.sensor_fit = "VERTICAL"
cam.data.sensor_height = 32
cam.data.lens = 48
ratio = render.resolution_x/render.resolution_y
for name, t in (("Start",0), ("Contact",a), ("Release",b), ("Settle",1)):
    scene.timeline_markers.new(name,frame=1+round(t*(scene.frame_end-1)))
# Keep focal length and the framing envelope stable through blocking changes.
extent = max(abs(position(i,u).x) for i in range(1,n+1) for u in (0,a,b,1))
if camera == "track":
    extent = max(abs(position(i,u).x - position(lead,u).x * move)
                 for i in range(1,n+1) for u in (0,a,b,1))
if camera == "pan":
    extent += .34*move
if action == "cross":
    extent += .23
base = {"wide":3.18,"full":2.42,"medium":1.64,"close":.98}[plan["framing"]]
if plan["framing"] != "close":
    base = max(base,(2*extent+.59)/ratio)
    if action == "cross" or camera == "arc":
        base += .42
for frame in range(1,scene.frame_end+1):
    t = (frame-1)/(scene.frame_end-1)
    center = object_center(t)
    key(prop,"location",center)
    for player in players:
        player.animate(t,center)
    progress = ease(t,0,1)
    field = base
    target = Vector((0,0,{"wide":.94,"full":.94,"medium":1.25,"close":1.40}[plan["framing"]]))
    theta = 0
    if camera in ("push","pull"):
        field *= 1 + .34*move*(1-progress if camera=="push" else progress)
    elif camera=="track":
        target.x = position(lead,t).x * move
    elif camera=="arc":
        theta = sign*move*(progress-.5)*1.17
    elif camera=="pan":
        target.x = sign*move*.68*(progress-.5)
    if plan["framing"]=="close":
        target.x += center.x if action in ("handoff","place","draw") else position(lead,t).x
        if action in ("handoff","place","draw"):
            target.z = center.z
    at = Vector((0,0,1.18)) + Vector((math.sin(theta),-math.cos(theta),0))*field*1.5
    if camera=="track":
        at.x += target.x
    key(cam,"location",at)
    key(cam,"rotation_euler",(target-at).to_track_quat("-Z","Y").to_euler())
scene.frame_set(1)
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=="VIEW_3D":
            area.spaces.active.region_3d.view_perspective="CAMERA"
            area.spaces.active.shading.color_type="MATERIAL"
bpy.ops.wm.save_as_mainfile(filepath=str(root/"scene.blend"),compress=True)
render.filepath = str(root / "preview.mp4")
bpy.ops.render.render(animation=True)
