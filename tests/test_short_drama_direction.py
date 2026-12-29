"""H3 reference roles, performance cues and take identity. No model serving."""

import pytest

from common.comfyui import ColabOneShortDramaSpec
from server import short_drama as drama


def _episode(**shot):
    return ColabOneShortDramaSpec.model_validate({
        "project_id": "visit", "title": "来客", "quality": "draft",
        "shots": [{"shot_id": "s1", "seed": 18, "duration_seconds": 5,
                   "visual_prompt": "A shadow crosses the door.", **shot}],
    })


def _graph(spec):
    shot = spec.shots[0]
    return drama.colabone_h3_graph(
        spec, shot, drama.colabone_h3_models(81920, drama._variant(shot)), shot.media(),
        motion_video="blocking.mp4" if shot.motion_sheets else "",
    )


def test_composition_alone_is_spatial_guidance_without_a_time_or_actor():
    graph = _graph(_episode(kind="cutaway", scene_image="room"))
    prompt = graph["5"]["inputs"]["prompt"]
    assert "summary: [reference generation]" in prompt
    assert "keyframe completion" not in prompt and "fully_preserved" not in prompt
    assert "<Picture 1> ([Shot 1] composition): partially_preserved" in prompt
    assert "<Picture 1> establishes the composition" in prompt
    assert "set layout, furnishings, light direction and screen axis" in prompt
    assert "framing, depth, occlusion" in prompt and "viewpoint evolve as directed" in prompt
    assert "Ignore extra people, text and temporary props" in prompt
    assert "The frame contains no people." in prompt
    assert "<Subject" not in prompt and "listener" not in prompt and "mannequin" not in prompt
    assert all(node["class_type"] != "MiniMaxH3AddGuide" for node in graph.values())


@pytest.mark.parametrize("start,end", [("", ""), ("opening", ""), ("", "closing"), ("opening", "closing")])
def test_only_supplied_endpoints_are_hard_guides_alongside_cast_composition_and_motion(start, end):
    spec = _episode(start_keyframe=start, end_keyframe=end, scene_image="room", motion_sheets=["sheet"] * 4,
                    cast_images=["a", "b", "a2"], cast_image_names=["performer 10", "performer 1", "performer 10"],
                    visual_prompt="Performer 10 takes the parcel from performer 1.")
    graph = _graph(spec)
    prompt = graph["5"]["inputs"]["prompt"]
    guides = [node["inputs"] for node in graph.values() if node["class_type"] == "MiniMaxH3AddGuide"]
    expected = [(0, start), (spec.shots[0].native_frames() - 1, end)]
    assert [(g["frame_idx"], graph[g["image"][0]]["inputs"]["image"]) for g in guides] == [
        (idx, image) for idx, image in expected if image
    ]
    fixed_pictures = [line for line in prompt.splitlines() if line.startswith("<Picture") and "fully_preserved" in line]
    assert len(fixed_pictures) == len(guides)
    assert ("keyframe completion" in prompt) == bool(guides)
    assert ("Fit the rehearsal motion" in prompt) == bool(guides)
    room = len(guides) + 1
    expected_sources = [f"<Picture {i}>" for i in range(1, room + 1)] + ["<Subject 1>", "<Subject 2>", "<Video 1>"]
    assert "Follow the defined roles of " + ", ".join(expected_sources) + "." in prompt
    assert f"<Picture {room}> establishes the composition" in prompt
    assert f"performer 10, the same individual in <Picture {room + 1}>, <Picture {room + 3}>" in prompt
    assert "<Subject 1> takes the parcel from <Subject 2>." in prompt
    assert prompt.count("fully_preserved - facial features, hair, build and wardrobe only") == 2
    assert "ignore portrait backgrounds, poses, expressions" in prompt
    assert "<Video 1> ([Shot 1] blocking): partially_preserved" in prompt
    assert "Colors identify performers only" in prompt and "shift weight" in prompt
    assert "blank mannequin faces" in prompt and "receiving grip before release" in prompt
    assert "listener" not in prompt


def test_first_audible_dialogue_sets_the_listener_independently_of_voiceovers():
    spec = _episode(
        cast_images=["a", "b", "b2"], cast_image_names=["performer 8", "performer 3", "performer 3"],
        line_cue="start", dialogues=[
            {"delivery": "narration", "text_primary": "天已黑了。"},
            {"delivery": "inner", "speaker_name": "performer 8", "text_primary": "是他吗？"},
            {"speaker_name": "performer 3", "text_primary": "小心！"},
            {"speaker_name": "performer 8", "text_primary": "我知道。"},
        ],
    )
    prompt = _graph(spec)["5"]["inputs"]["prompt"]
    assert "<Subject 1> listens to <Subject 2>" in prompt
    assert "until the key words or visible change register" in prompt
    assert "urgent commands at their audible onset" in prompt
    assert "automatic nods and mirrored gestures" in prompt
    assert "without reacting to those words" in prompt and "first syllable" not in prompt
    assert "Inner monologue in the voice of <Subject 1> (S2)" in prompt
    assert "<Subject 2> (S3) speaks" in prompt and "<Subject 1> (S2) speaks" in prompt
    assert prompt.index("天已黑了。") < prompt.index("A shadow") < prompt.index("是他吗？") < prompt.index("小心！")
    assert prompt.count("<d>") == 4


def test_unpictured_participant_leaves_listener_assignment_to_the_directed_action():
    spec = _episode(
        cast_images=["a", "b"], cast_image_names=["performer 8", "performer 3"],
        visual_prompt="Performer 8 warns performer 1. Performer 3 continues reading.",
        dialogues=[{"speaker_name": "performer 8", "text_primary": "当心。"}], line_cue="start",
    )
    prompt = _graph(spec)["5"]["inputs"]["prompt"]
    assert "addressed listener" in prompt and "Others keep their own timing" in prompt
    assert "<Subject 2> listens to" not in prompt and "<Subject 3>" not in prompt
    assert prompt.index("当心。") < prompt.index("<Subject 1> warns performer 1.")


@pytest.mark.parametrize("delivery", ["narration", "inner"])
def test_a_private_line_cannot_cue_a_listener_even_with_two_actors(delivery):
    spec = _episode(
        cast_images=["a", "b"], cast_image_names=["performer 1", "performer 2"], line_cue="start",
        dialogues=[{"delivery": delivery, "speaker_name": "performer 2", "text_primary": "该走了。"}],
    )
    prompt = _graph(spec)["5"]["inputs"]["prompt"]
    assert prompt.index("该走了。") < prompt.index("A shadow")
    assert "without reacting to those words" in prompt and "all visible lips remain closed" in prompt
    assert not any(word in prompt for word in ["listener", "listens to", "first syllable", "on-camera line"])


@pytest.mark.parametrize("refs", [{"scene_image": "room"}, {"start_keyframe": "opening", "end_keyframe": "closing"}])
def test_narrated_possibility_is_not_a_visual_cue_in_an_empty_insert(refs):
    spec = _episode(kind="cutaway", visual_prompt="A closed book rests on the table.", line_cue="start",
                    dialogues=[{"delivery": "narration", "text_primary": "谁拿到它，谁就赢了。"}], **refs)
    prompt = _graph(spec)["5"]["inputs"]["prompt"]
    assert prompt.index("audio only") < prompt.index("谁拿到它") < prompt.index("A closed book")
    assert "only in the voiceover" in prompt and "No hands" in prompt
    assert "unless the visual direction moves them" in prompt
    assert prompt.count("谁拿到它，谁就赢了。") == 1


def test_portrait_angles_of_one_actor_do_not_create_a_listener():
    spec = _episode(cast_images=["front", "side"], cast_image_names=["A", "A"],
                    dialogues=[{"speaker_name": "A", "text_primary": "早。"}])
    prompt = _graph(spec)["5"]["inputs"]["prompt"]
    assert "<Subject 1> (S1) speaks" in prompt
    assert not any(word in prompt for word in ["<Subject 2>", "listener", "urgent commands", "voiceover"])


def test_cutaway_with_leftover_portraits_and_rehearsal_never_stages_a_speaker():
    spec = _episode(kind="cutaway", cast_images=["a"], cast_image_names=["A"], motion_sheets=["sheet"] * 4,
                    dialogues=[{"speaker_name": "A", "text_primary": "别走。"}], line_cue="start")
    prompt = _graph(spec)["5"]["inputs"]["prompt"]
    assert "The frame contains no people." in prompt and "off-screen voiceover" in prompt
    assert "all visible lips remain closed" in prompt and "Discard rehearsal figures" in prompt
    assert not any(word in prompt for word in ["<Subject", "articulates", "mannequin hands", "listener"])


def test_composition_change_invalidates_take_and_preserves_legacy_audio_only_lookup(tmp_path):
    spec = _episode(scene_image="room")
    shot = spec.shots[0]
    models = drama.colabone_h3_models(81920)
    key = drama._take_key(spec, shot, models, ["room"], "draft")
    assert key[5] == _graph(spec)["5"]["inputs"]["prompt"]
    stale = list(key)
    stale[5] = key[5].replace("[reference generation]", "[keyframe completion]")
    drama._cached_clip(tmp_path, stale).write_bytes(b"stale")
    assert drama._approved_draft(tmp_path, spec, shot, models, ["room"], 81920) is None
    legacy = drama._take_key(spec, shot, models, ["room"], "draft", legacy=True)
    assert "fully_preserved - setting, lighting and viewpoint" in legacy[5]
    audio = drama._cached_clip(tmp_path, legacy)
    audio.write_bytes(b"legacy")
    assert drama._approved_draft(tmp_path, spec, shot, models, ["room"], 81920) == audio
    assert not drama._cached_clip(tmp_path, key).exists()
