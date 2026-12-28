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


class Mannequin:
    def __init__(self, i, d=1):
        self.i = i
        self.d = d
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

bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.sensor_fit = "VERTICAL"
cam.data.sensor_height = 32
cam.data.lens = 48
ratio = render.resolution_x/render.resolution_y
for name, t in (("Start",0), ("Contact",a), ("Release",b), ("Settle",1)):
    scene.timeline_markers.new(name,frame=1+round(t*(scene.frame_end-1)))


def finish():
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=="VIEW_3D":
                area.spaces.active.region_3d.view_perspective="CAMERA"
                area.spaces.active.shading.color_type="MATERIAL"
    bpy.ops.wm.save_as_mainfile(filepath=str(root/"scene.blend"),compress=True)
    render.filepath = str(root / "preview.mp4")
    bpy.ops.render.render(animation=True)
