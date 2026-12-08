"""Offline guards for the explicitly selected experimental upstream checkout."""
import hashlib

import pytest

from tools import avatar_mini_experiment as experiment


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
