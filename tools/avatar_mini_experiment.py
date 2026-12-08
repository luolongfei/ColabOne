"""Opt-in, isolated Avatar-Mini drift experiments; not a production engine.

Patches only an explicitly supplied SGLang checkout at the pinned experimental
revision. The default inference path remains unchanged. GPU acceptance is still
required before treating portrait reference conditioning as a drift remedy.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

COLABONE_SGLANG_REVISION = "5a39075c97b65fb645a51940eac631ed64fe328c"
COLABONE_BASE = "python/sglang/multimodal_gen/runtime/"
COLABONE_FILES = {
    "adapter": ("entrypoints/openai/realtime/adapters/vidu_s3_realtime_adapter.py",
                "1485d7b64eda8074ec4e85d11d1077d996eb2fa81056e9bcba06d1e15e64d32b"),
    "stages": ("pipelines_core/stages/model_specific_stages/vidu_s3.py",
               "2a2f9b3c3f4e50b7a478b5982415312eb342b5105477cd5a9e87dff57106ef5d"),
    "media": ("pipelines_core/stages/model_specific_stages/vidu_s3_media.py",
              "e8ba794f89361272d83c9403f620ae2b780acc2356aa739211e47455d9abcc44"),
}


def colabone_replace(text: str, before: str, after: str, count: int = 1) -> str:
    if text.count(before) != count:
        raise ValueError(f"Pinned source anchor mismatch: {before[:70]!r}")
    return text.replace(before, after)


def colabone_patched_sources(sources: dict[str, str]) -> dict[str, str]:
    result = dict(sources)
    adapter = result["adapter"]
    adapter = colabone_replace(adapter, '        self.size: str | None = None\n',
        '        self.size: str | None = None\n        self.colabone_portrait_reference = False\n')
    adapter = colabone_replace(adapter, '        self.size = None\n',
        '        self.size = None\n        self.colabone_portrait_reference = False\n')
    adapter = colabone_replace(adapter, '        state.size = condition_inputs.get("size")\n',
        '        state.size = condition_inputs.get("size")\n'
        '        anchor = condition_inputs.get("colabone_portrait_reference", False)\n'
        '        if not isinstance(anchor, bool):\n'
        '            raise ValueError("colabone_portrait_reference must be a boolean")\n'
        '        if anchor and variant != "avatar-mini":\n'
        '            raise ValueError("portrait reference experiment requires avatar-mini")\n'
        '        state.colabone_portrait_reference = anchor\n')
    adapter = colabone_replace(adapter,
        '            condition_inputs={VIDU_REALTIME_PCM_CONDITION: pcm},\n',
        '            condition_inputs={VIDU_REALTIME_PCM_CONDITION: pcm,\n'
        '                              "colabone_portrait_reference": state.colabone_portrait_reference},\n')
    result["adapter"] = adapter

    media = result["media"]
    media = colabone_replace(media, '        self.latent_start = 0\n',
        '        self.latent_start = 0\n'
        '        self.colabone_portrait_latent = None\n'
        '        self.colabone_trace_id = None\n')
    media = colabone_replace(media,
        '        self.previous_wave = self.reference_latent = None\n',
        '        self.previous_wave = self.reference_latent = None\n'
        '        self.colabone_portrait_latent = None\n'
        '        self.colabone_trace_id = None\n')
    result["media"] = media

    stages = result["stages"]
    stages = colabone_replace(stages,
        '        first = batch.block_idx == 0\n        base = ViduS3AvatarBackboneRequest(\n'
        '            resolution=(batch.height // 2, batch.width // 2), seed=seed\n        )\n',
        '        first = batch.block_idx == 0\n'
        '        if first and batch.condition_inputs.get("colabone_portrait_reference", False):\n'
        '            state.colabone_portrait_latent = batch.latents.detach().cpu().clone()\n'
        '        references = (() if state.colabone_portrait_latent is None else\n'
        '                      (state.colabone_portrait_latent.to(self.model.device),))\n'
        '        base = ViduS3AvatarBackboneRequest(\n'
        '            resolution=(batch.height // 2, batch.width // 2), seed=seed,\n'
        '            references=references, cache_references=bool(references),\n'
        '        )\n')
    stages = colabone_replace(stages,
        '        extra["windows"] = [torch.cat(outputs, dim=2)]\n        return batch\n',
        '        extra["windows"] = [torch.cat(outputs, dim=2)]\n'
        '        colabone_avatar_trace(batch, state, "backbone", extra["windows"][0], self.model)\n'
        '        return batch\n')
    stages = colabone_replace(stages,
        '                z = self.model.infer(req)\n            frames = self.vae.decode_chunk(\n',
        '                z = self.model.infer(req)\n'
        '            colabone_avatar_trace(batch, state, "refiner", z)\n'
        '            frames = self.vae.decode_chunk(\n')
    # This helper is dormant unless the isolated server explicitly enables it.
    # It records LR/HR tensors before decoding, so comparisons can locate drift
    # without conflating it with the causal VAE or video transport.
    stages += '''

def colabone_avatar_trace(batch, state, stage, latent, model=None):
    import hashlib
    import json
    import os
    import uuid
    from pathlib import Path

    directory = os.environ.get("COLABONE_AVATAR_DIAGNOSTICS_DIR")
    if not directory:
        return
    interval = int(os.environ.get("COLABONE_AVATAR_TRACE_CHUNKS", "120"))
    if interval < 1:
        raise ValueError("COLABONE_AVATAR_TRACE_CHUNKS must be positive")
    if batch.block_idx % interval:
        return
    if state.colabone_trace_id is None:
        state.colabone_trace_id = uuid.uuid4().hex
    target = Path(directory) / state.colabone_trace_id
    target.mkdir(parents=True, exist_ok=True)
    cpu = latent.detach().cpu().contiguous()
    raw = cpu.view(torch.uint8).numpy().tobytes()
    record = dict(chunk=batch.block_idx, stage=stage, quality=batch.quality,
                  shape=list(cpu.shape), sha256=hashlib.sha256(raw).hexdigest(),
                  reference_enabled=state.colabone_portrait_latent is not None,
                  seed=batch.seed, resolution=[batch.width, batch.height])
    if model is not None:
        record.update(cache_chunks=len(model.cache), sink_chunks=model.sink_chunks,
                      window_chunks=model.window_chunks)
    torch.save(cpu, target / f"{stage}-{batch.block_idx:06d}.pt")
    with (target / "trace.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps(record) + "\\n")
'''
    result["stages"] = stages
    for name, source in result.items():
        ast.parse(source, filename=name)
    return result


def colabone_patch_checkout(checkout: Path, *, check_only: bool = False) -> list[Path]:
    sources = {}
    paths = {}
    for name, (relative, expected) in COLABONE_FILES.items():
        path = checkout / COLABONE_BASE / relative
        if path.is_symlink() or not path.resolve().is_relative_to(checkout.resolve()):
            raise ValueError(f"Experimental source must stay inside the checkout: {path}")
        raw = path.read_bytes()
        # Git checkouts may use CRLF; fingerprint canonical upstream text.
        raw = raw.replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Expected pristine pinned SGLang source: {path}")
        sources[name] = raw.decode("utf-8")
        paths[name] = path
    patched = colabone_patched_sources(sources)
    # Validate every source before writing any file.
    if not check_only:
        staging = Path(tempfile.mkdtemp(prefix=".colabone-avatar-patch-", dir=checkout))
        changed = []
        preserve_backup = False
        try:
            for name, source in patched.items():
                shutil.copy2(paths[name], staging / (name + ".original"))
                output = staging / (name + ".patched")
                output.write_text(source, encoding="utf-8", newline="\n")
                shutil.copymode(paths[name], output)
            try:
                for name, path in paths.items():
                    os.replace(staging / (name + ".patched"), path)
                    changed.append(name)
            except BaseException:
                for name in reversed(changed):
                    try:
                        os.replace(staging / (name + ".original"), paths[name])
                    except OSError:
                        preserve_backup = True
                if preserve_backup:
                    raise RuntimeError(f"Patch rollback failed; original files retained in {staging}")
                raise
        finally:
            if not preserve_backup:
                shutil.rmtree(staging)
    return list(paths.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path in colabone_patch_checkout(args.checkout, check_only=args.check):
        print(path)


if __name__ == "__main__":
    main()
