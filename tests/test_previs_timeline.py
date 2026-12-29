"""Run the renderer's arithmetic checks without Blender, a GPU or a writer."""
import importlib.util
from pathlib import Path

import pytest


def _timeline():
    path = Path(__file__).resolve().parents[1] / "console/internal/previs/timeline.py"
    spec = importlib.util.spec_from_file_location("colabone_timeline", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


timeline = _timeline()
scene = """
reach = ease(t, 0.5, start)
fall = ease(t, end, duration)
p = mix((-0.5, -0.21, 1.0), (0, -0.21, 1.2), reach)
actor(1, (-0.5, 0, 0), 0, right=p+(0, 0, -0.1), nod=12*fall)
ball("sphere",p,(0.1,0.1,0.1),(1,0,0))
camera((0.1*sin(t),-5+t/10,1+fall),(0,0,1),48+reach,4*fall)
"""


def _run(source):
    return timeline.colabone_timeline({"script": source, "count": 1, "seconds": 4, "start": 40, "end": 60})


def test_script_composes_independent_limb_prop_and_camera_curves():
    frames = _run(scene)
    assert len(frames) == 96
    assert frames[0][0][1][3] == (-0.5, -0.21, 0.9)
    assert frames[40][1]["sphere"][1][0] == (0, -0.21, 1.2)
    assert frames[40][0][1][3][2] == pytest.approx(1.1)
    assert frames[-1][2][2] == 49
    assert frames[-1][2][3] > 3.9


@pytest.mark.parametrize("invalid", [
    "import math", "for i in range(2): pass", "while True: pass", "p = t.__class__",
    "p = [1]*1000", "p = t ** 2", "x = 'x' * 100", "x = sin(t, 1)", "x = 1 / (1 - t)",
    "x = 1e309", "camera((1,1,1),(0,0,0),45)", "actor(2,(0,0,0),0)",
    "actor(1,(0,0,0),0)", "p = (0,0,0)[4]", "x = (t,)*3", "t = 0",
    "box('a',(0,0,0),(1,1,1),(t,0,0))", "a=0\n"*257,
    "x = " + "1+"*280 + "1", "x" * 16001, "x = lambda: 0",
    "box('duplicate', (1,1,1), (1,1,1), (1,0,0))\n"*2
])
def test_script_rejects_unsupported_commands_and_invalid_frames(invalid):
    with pytest.raises(timeline.ColabOneTimelineError):
        _run(scene + invalid)


def test_cutaway_tracks_props_without_inventing_a_performer():
    plan = {"count": 0, "seconds": 2, "start": 25, "end": 60,
            "script": 'box("door",(t,1,1),(1,.1,2),(.4,.4,.4))\ncamera((0,-3+t,1),(0,0,1),42)'}
    frames = timeline.colabone_timeline(plan)
    assert all(not cast for cast, _, _ in frames)
    assert frames[24][1]["door"][1][0] == (1, 1, 1)
    assert frames[24][2][0] == (0, -2, 1)
    plan["script"] += "\nactor(1,(0,0,0),0)"
    with pytest.raises(timeline.ColabOneTimelineError):
        timeline.colabone_timeline(plan)


def test_script_needs_one_camera_and_all_actors():
    with pytest.raises(timeline.ColabOneTimelineError):
        _run("actor(1,(0,0,0),0)")
    with pytest.raises(timeline.ColabOneTimelineError):
        _run("camera((0,-3,1),(0,0,1),48)")

def test_curl_and_wrist_pose_are_independent_and_legacy_scripts_stay_automatic():
    assert _run(scene)[0][0][1][-2:] == (None, None)
    source = scene.replace("nod=12*fall", "right_grip=1, left_grip=0, right_curl=reach, left_curl=1")
    frames = _run(source)
    assert frames[0][0][1][-4:] == (1, 0, 0, 1)
    assert frames[-1][0][1][-4:] == (1, 0, 1, 1)


@pytest.mark.parametrize("invalid", ["right_curl=-.01", "left_curl=1.01", "right_curl=(1,0,0)"])
def test_rejects_invalid_finger_controls(invalid):
    with pytest.raises(timeline.ColabOneTimelineError):
        _run(scene.replace("nod=12*fall", invalid))


def test_contact_checks_are_fixed_samples_and_do_not_change_animation():
    plan = {"script": scene, "count": 1, "seconds": 4, "start": 40, "end": 60}
    original = timeline.colabone_timeline(plan)
    plan["script"] += 'touch(1,"right","sphere",start)\ntouch(1,"left",1,"right",duration)\n'
    checks = []
    assert timeline.colabone_timeline(plan, checks) == original
    assert checks == [(39, (1, -1), "sphere"), (96, (1, 1), (1, -1))]


@pytest.mark.parametrize("command", [
    'touch(1,"right","missing",1)',
    'touch(1,"wrong","sphere",1)',
    'touch(2,"right","sphere",1)',
    'touch(1,"left",1,"left",1)',
    'touch(1,"left","sphere",t)',
    'touch(1,"left","sphere",duration+1)',
    'touch(1,"left","sphere",0)\n' * 25,
])
def test_invalid_contact_checks_are_rejected_before_render(command):
    with pytest.raises(timeline.ColabOneTimelineError):
        _run(scene + command)


def _layout(rule, camera="(0,-5,1),(0,0,1),48", tip="(.5,0,1)", portrait=True):
    script = f'''ball("body",(0,0,1),(.2,.2,.2),(.8,.4,0))
rod("spout",{tip}-(.02,0,0),{tip}+(.02,0,0),.02,(.8,.4,0))
camera({camera})
{rule}'''
    return timeline.colabone_timeline(dict(script=script, seconds=2, count=0,
                                           start=25, end=75, portrait=portrait))


def test_previs_screen_order_uses_camera_space_and_validates_every_frame():
    test = 'screen("spout","body","right",0,duration)'
    assert _layout(test) == _layout("")
    with pytest.raises(timeline.ColabOneTimelineError, match="第 1 帧.*右方"):
        _layout(test, "(0,5,1),(0,0,1),48")
    with pytest.raises(timeline.ColabOneTimelineError, match="第 25 帧.*右方") as info:
        _layout(test, tip="(.5*abs(1-t),0,1)")
    assert info.value.line == 4
    _layout('screen("spout","body","right",start)', tip="(.9-.9*t,0,1)")
    _layout('screen("spout","body","left",end,duration)', tip="(.9-.9*t,0,1)")
    _layout('screen("spout","body","below",0,duration)', "(0,-5,1),(0,0,1),48,90")
    _layout('screen("spout","body","above",0,duration)', "(0,0,6),(0,0,1),48", "(0,.5,1)")
    _layout(test, "(0,0,-4),(0,0,1),48", "(-.5,0,1)")


def test_previs_screen_checks_depth_and_projected_rod_midpoint_including_end():
    # Spout is further right in world space but appears to the left.
    _layout('screen("spout","body","left",0)', "(1,-5,1),(1,0,1),35", "(.25,-2,1)")
    _layout('screen("spout","body","right",0)', tip="(.015,0,1)")
    for tip in ["(.25,-6,1)", "(.5,0,4)", "(t/2,0,1)"]:
        with pytest.raises(timeline.ColabOneTimelineError, match="中心不在画内"):
            _layout('screen("spout","body","right",duration)', tip=tip)
    _layout('screen("spout","body","right",duration)', tip="(t/2,0,1)", portrait=False)


@pytest.mark.parametrize("rule", [
    'screen("spout","body","right")', 'screen("spout","body","front",0)',
    'screen("spout","spout","left",0)', 'screen("spout","absent","left",0)',
    'screen("spout","body","right",t)', 'screen("spout","body","left",end,start)',
    'screen("spout","body","right",0,duration+.01)', 'screen(1,"body","right",0)',
    'screen("spout","body","right",0)\n' * 25,
])
def test_previs_rejects_invalid_screen_order_requests(rule):
    with pytest.raises(timeline.ColabOneTimelineError):
        _layout(rule)
