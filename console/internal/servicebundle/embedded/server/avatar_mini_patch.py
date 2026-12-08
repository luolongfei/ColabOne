"""Pinned SGLang corrections for the opt-in Avatar-Mini experimental engine.

Patches only an explicitly supplied SGLang checkout at the pinned revision
(also merged as fba287ba3613bb3d0d997b1c655bcaddd6f1e2d6). Both condition_inputs
switches default to false: colabone_refiner_feedback restores the official
last-decoded-frame reference contract; colabone_portrait_reference adds the
original LR portrait as a persistent backbone reference. Measure them separately
before attributing visual improvements or treating either as production-ready.
Stateful requests use one in-flight scheduler RPC; raw frame transmission still
overlaps generation. Independent ZMQ request sockets can otherwise deliver the
next block before its predecessor has initialized or advanced the session.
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
    "mini": ("models/dits/vidu_s3/mini.py", "362d9f6b5464224eda699ce3e30c84eaa6dff3d49c075a7866be2846bc9466d0"),
    "adapter": ("entrypoints/openai/realtime/adapters/vidu_s3_realtime_adapter.py",
                "1485d7b64eda8074ec4e85d11d1077d996eb2fa81056e9bcba06d1e15e64d32b"),
    "stages": ("pipelines_core/stages/model_specific_stages/vidu_s3.py",
               "2a2f9b3c3f4e50b7a478b5982415312eb342b5105477cd5a9e87dff57106ef5d"),
    "media": ("pipelines_core/stages/model_specific_stages/vidu_s3_media.py",
              "e8ba794f89361272d83c9403f620ae2b780acc2356aa739211e47455d9abcc44"),
}

COLABONE_REFINER_FEEDBACK_SOURCE = '''

def colabone_update_refiner_reference(vae, state, frames, *, enabled):
    if enabled:
        # Match the official streaming contract: the HR prefix is the previous
        # decoded frame, while the original portrait remains the backbone sink.
        state.reference_latent = vae.encode(frames[:, :, -1:], image=True).detach()
'''


def colabone_replace(text: str, before: str, after: str, count: int = 1) -> str:
    if text.count(before) != count:
        raise ValueError(f"Pinned source anchor mismatch: {before[:70]!r}")
    return text.replace(before, after)


def colabone_ordered_realtime_adapter(source: str) -> str:
    return colabone_replace(source,
        "    # The worker runs a session's chunks in order; queuing the next one hides\n"
        "    # the previous chunk's frame transport from the GPU.\n"
        "    max_inflight_chunks = 2\n",
        "    # Stateful RPCs must complete in order: independent ZMQ sockets can\n"
        "    # reorder requests. The sequential loop still overlaps frame sending.\n"
        "    max_inflight_chunks = 1\n")



def colabone_cache_caption_source(source: str) -> str:
    # Caption self-attention has no audio/video inputs. Reuse each block's
    # caption KV and output until a new prompt, prefill, or reset invalidates it.
    source = colabone_replace(source, "import math\n", "import math\nimport os\n")
    signature = "        caption_counts,\n    ):\n"
    source = colabone_replace(source, signature,
        "        caption_counts,\n        colabone_caption=None,\n    ):\n", count=2)
    begin = source.index("        cqkv = sequence_to_heads(\n")
    end = source.index("        audio_counts = sequence_counts", begin)
    original = source[begin:end].rstrip()
    source = source[:begin] + ("        if colabone_caption is None:\n" +
        "\n".join("    " + line if line else line for line in original.splitlines()) +
        "\n        else:\n            ck, cv = colabone_caption\n            caption_out = None\n\n") + source[end:]
    source = colabone_replace(source, "            self.norm.scaled(caption, cs),\n",
        "            self.norm.scaled(caption, cs) if colabone_caption is None else None,\n", count=2)
    # The other occurrence belongs to editing; it must remain unchanged.
    editing_start = source.index("    def prefill_editing(self, reference, caption, reference_rope, reference_segment):", source.index("class DenseBlock"))
    prefix, editing = source[:editing_start], source[editing_start:]
    editing = editing.replace("self.norm.scaled(caption, cs) if colabone_caption is None else None", "self.norm.scaled(caption, cs)")
    source = prefix + editing
    anchor = "            caption_counts,\n        )\n        if self.c_mlp is not None:\n"
    source = colabone_replace(source, anchor,
        "            caption_counts,\n            colabone_caption=None if colabone_caption is None else colabone_caption[1],\n"
        "        )\n        if colabone_caption is not None:\n            caption = colabone_caption[0]\n"
        "        elif self.c_mlp is not None:\n")
    source = colabone_replace(source, "        caption = self.prepare_caption(request, prefill)\n",
        "        caption = self.prepare_caption(request, prefill)\n"
        "        cache_caption = os.environ.get('COLABONE_AVATAR_STATIC_CAPTION_CACHE') == '1'\n"
        "        reuse_caption = cache_caption and not prefill and request.prompt is None and bool(self.colabone_caption_cache)\n"
        "        caption_cache = self.colabone_caption_cache if reuse_caption else ()\n"
        "        new_caption_cache = []\n")
    source = colabone_replace(source, "        caption_tokens = self.c_embed(split_sequence(caption, self.cp_group))\n",
        "        caption_tokens = None if reuse_caption else self.c_embed(split_sequence(caption, self.cp_group))\n")
    source = colabone_replace(source, "                    caption_counts,\n                )\n            )\n            conditions.append(condition)\n",
        "                    caption_counts,\n                    colabone_caption=caption_cache[i] if reuse_caption else None,\n"
        "                )\n            )\n"
        "            if cache_caption:\n                new_caption_cache.append((caption_tokens, condition.caption))\n"
        "            conditions.append(condition)\n")
    source = colabone_replace(source, "        # Sink KV is clean (t=0) unless sink_clean is off.",
        "        self.colabone_caption_cache = tuple(new_caption_cache)\n\n        # Sink KV is clean (t=0) unless sink_clean is off.")
    source = colabone_replace(source, "        self.static_conditions: tuple[EditingConditions, ...] = ()\n",
        "        self.static_conditions: tuple[EditingConditions, ...] = ()\n        self.colabone_caption_cache = ()\n")
    return source

def colabone_patched_sources(sources: dict[str, str]) -> dict[str, str]:
    result = dict(sources)
    result["mini"] = colabone_cache_caption_source(result["mini"])
    adapter = colabone_ordered_realtime_adapter(result["adapter"])
    adapter = colabone_replace(adapter, '        self.size: str | None = None\n',
        '        self.size: str | None = None\n        self.colabone_portrait_reference = False\n'
        '        self.colabone_refiner_feedback = False\n')
    adapter = colabone_replace(adapter, '        self.size = None\n',
        '        self.size = None\n        self.colabone_portrait_reference = False\n'
        '        self.colabone_refiner_feedback = False\n')
    adapter = colabone_replace(adapter, '        state.size = condition_inputs.get("size")\n',
        '        state.size = condition_inputs.get("size")\n'
        '        anchor = condition_inputs.get("colabone_portrait_reference", False)\n'
        '        if not isinstance(anchor, bool):\n'
        '            raise ValueError("colabone_portrait_reference must be a boolean")\n'
        '        if anchor and variant != "avatar-mini":\n'
        '            raise ValueError("portrait reference experiment requires avatar-mini")\n'
        '        state.colabone_portrait_reference = anchor\n'
        '        feedback = condition_inputs.get("colabone_refiner_feedback", False)\n'
        '        if not isinstance(feedback, bool):\n'
        '            raise ValueError("colabone_refiner_feedback must be a boolean")\n'
        '        state.colabone_refiner_feedback = feedback\n')
    adapter = colabone_replace(adapter,
        '            condition_inputs={VIDU_REALTIME_PCM_CONDITION: pcm},\n',
        '            condition_inputs={VIDU_REALTIME_PCM_CONDITION: pcm,\n'
        '                              "colabone_portrait_reference": state.colabone_portrait_reference,\n'
        '                              "colabone_refiner_feedback": state.colabone_refiner_feedback},\n')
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
    stages = colabone_replace(stages,
        '            state.latent_start += window.size(2)\n',
        '            colabone_update_refiner_reference(\n'
        '                self.vae, state, frames,\n'
        '                enabled=batch.condition_inputs.get("colabone_refiner_feedback", False),\n'
        '            )\n'
        '            state.latent_start += window.size(2)\n')
    stages += COLABONE_REFINER_FEEDBACK_SOURCE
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
                  refiner_feedback=batch.condition_inputs.get("colabone_refiner_feedback", False),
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
