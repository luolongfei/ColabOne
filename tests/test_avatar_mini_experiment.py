"""Offline guards for the explicitly selected experimental upstream checkout."""
import hashlib
from types import SimpleNamespace

import pytest

from tools import avatar_mini_experiment as experiment


def test_colabone_stateful_dispatch_preserves_frame_overlap_without_rpc_reordering():
    source = '''class ColabOneAdapter:
    # The worker runs a session's chunks in order; queuing the next one hides
    # the previous chunk's frame transport from the GPU.
    max_inflight_chunks = 2
    async_raw_frames = True
'''
    namespace = {}
    exec(experiment.colabone_ordered_realtime_adapter(source), namespace)
    adapter = namespace['ColabOneAdapter']()
    # Each new RPC uses an independent ZMQ connection. A second outstanding
    # request can arrive first, even though output frames are sent in order.
    assert adapter.max_inflight_chunks == 1
    assert adapter.async_raw_frames is True
    with pytest.raises(ValueError, match='anchor mismatch'):
        experiment.colabone_ordered_realtime_adapter(source.replace('= 2', '= 3'))


def test_colabone_refiner_feedback_uses_latest_decoded_frame_without_reset():
    class ColabOneFrames:
        def __init__(self, values):
            self.values = tuple(values)

        def __getitem__(self, key):
            assert key == (slice(None), slice(None), slice(-1, None))
            return ColabOneFrames(self.values[-1:])

    namespace = {}
    exec(experiment.COLABONE_REFINER_FEEDBACK_SOURCE, namespace)
    update = namespace['colabone_update_refiner_reference']
    original = object()
    state = SimpleNamespace(reference_latent=original, latent_start=4)
    encoded = []
    def encode(pixels, *, image):
        assert image is True
        encoded.append(pixels)
        return SimpleNamespace(detach=lambda: pixels)
    vae = SimpleNamespace(encode=encode)
    # Each refiner call must receive the previous chunk's last frame, not the
    # source portrait or its first frame. Disabling the experiment costs no encode.
    first = ColabOneFrames(range(13))
    second = ColabOneFrames(range(13, 25))
    update(vae, state, first, enabled=False)
    assert state.reference_latent is original and encoded == []
    update(vae, state, first, enabled=True)
    assert state.reference_latent.values == (12,)
    update(vae, state, second, enabled=True)
    assert state.reference_latent.values == (24,)
    assert len(encoded) == 2 and encoded[0].values == (12,)
    assert state.latent_start == 4


def test_colabone_experiment_rejects_modified_checkout_before_any_write(tmp_path, monkeypatch):
    originals = {"adapter": b"pristine\n", "stages": b"unexpected modification\n"}
    monkeypatch.setattr(experiment, "COLABONE_BASE", "")
    monkeypatch.setattr(experiment, "COLABONE_FILES", {
        name: (name + ".py", hashlib.sha256(b"pristine\n").hexdigest())
        for name in originals
    })
    for name, content in originals.items():
        (tmp_path / (name + ".py")).write_bytes(content)
    with pytest.raises(ValueError, match="pristine pinned"):
        experiment.colabone_patch_checkout(tmp_path)
    assert {name: (tmp_path / (name + ".py")).read_bytes() for name in originals} == originals


def test_colabone_experiment_rejects_missing_or_ambiguous_patch_anchor():
    for source in ("unrelated", "anchor anchor"):
        with pytest.raises(ValueError, match="anchor mismatch"):
            experiment.colabone_replace(source, "anchor", "replacement")


def test_colabone_experiment_rolls_back_partial_patch(tmp_path, monkeypatch):
    names = ["adapter", "stages", "media"]
    raw = b"original = True\r\n"
    monkeypatch.setattr(experiment, "COLABONE_BASE", "")
    monkeypatch.setattr(experiment, "COLABONE_FILES", {
        name: (name + ".py", hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()) for name in names
    })
    monkeypatch.setattr(experiment, "colabone_patched_sources", lambda sources: {name: "patched = True\n" for name in sources})
    for name in names:
        (tmp_path / (name + ".py")).write_bytes(raw)
    replace = experiment.os.replace
    def fail_second(source, target):
        if source.name == "stages.patched":
            raise OSError("simulated filesystem failure")
        return replace(source, target)
    monkeypatch.setattr(experiment.os, "replace", fail_second)
    with pytest.raises(OSError, match="filesystem failure"):
        experiment.colabone_patch_checkout(tmp_path)
    assert all((tmp_path / (name + ".py")).read_bytes() == raw for name in names)
    assert not list(tmp_path.glob(".colabone-avatar-patch-*"))
