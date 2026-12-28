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
