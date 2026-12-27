"""Continuous instrumental scoring on the same Colab runtime as the H3 edit."""

from __future__ import annotations

import hashlib
import json
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from common.comfyui import ColabOneDramaMusicCue, ColabOneShortDramaSpec
from server.anime_drama import COLABONE_ANIME_MODEL_FILES, build_acestep_15_bgm_graph
from server.digital_human import _run_ffmpeg_command

_RATE = 48000
# One continuous performance per mood, including across reaction cuts. A
# full-minute scene needs no loop. Long films reuse material with crossfades.
_THEME_SECONDS = 90
_MODEL = {k: v for k, v in COLABONE_ANIME_MODEL_FILES["acestep_15_turbo_aio"].items() if k != "engine_group"}
COLABONE_DRAMA_SCORE_REVISION = "ace15-underscore-v1-" + _MODEL["sha256"]

# A shared piano and string ensemble, relative keys and related tempos let
# the same musical idea return in a different light after a dramatic turn.
_MOODS = {
    "tender": ("温情", 72, "intimate felt piano, tender rising phrases, delicate legato strings"),
    "suspense": ("悬念", 96, "uneasy cello ostinato, ticking violas, tense suspended harmonies"),
    "action": ("动作", 144, "propulsive spiccato strings, punchy low orchestral drums, urgent accents"),
    "relief": ("释然", 72, "gentle resolving piano motif, soft strings exhaling, restful cadence"),
    "playful": ("轻喜", 120, "dry pizzicato strings, witty staccato piano, comic rests and accents"),
    "somber": ("沉郁", 72, "spare low piano, mournful solo cello, long suspended notes"),
    "wonder": ("惊叹", 96, "shimmering strings, piano arpeggios, luminous expanding harmony"),
    "neutral": ("铺陈", 96, "quiet piano pulse, subtle string textures, restrained narrative underscore"),
}


@dataclass(frozen=True)
class _Passage:
    mood: str
    seconds: int
    offset: int = 0


def _plan(spec: ColabOneShortDramaSpec) -> tuple[list[_Passage], dict[str, dict]]:
    if not spec.score or spec.score.mode != "auto":
        raise ValueError("请先启用自动配乐")
    cues = spec.score.cues
    themes: dict[str, list[tuple[ColabOneDramaMusicCue, int]]] = {}
    runs: list[_Passage] = []
    for i, cue in enumerate(cues):
        stop = cues[i + 1].start - 1 if i + 1 < len(cues) else len(spec.shots)
        seconds = sum(s.duration_seconds for s in spec.shots[cue.start - 1:stop])
        if cue.mood != "silence":
            themes.setdefault(cue.mood, []).append((cue, seconds))
        # A director can change dynamics every shot. Only change *music* at
        # a mood boundary. The mixer applies those dynamics on the original grid.
        if runs and runs[-1].mood == cue.mood:
            seconds += runs.pop().seconds
        runs.append(_Passage(cue.mood, seconds))

    # Music identity depends on the project and stage directions, never the
    # picture pass, upload IDs, clip hashes, retake counters or output size.
    seed = int(hashlib.sha256(spec.project_id.encode()).hexdigest()[:8], 16)
    keys = (("C major", "A minor"), ("F major", "D minor"), ("G major", "E minor"))[seed % 3]
    graphs = {}
    for mood, parts in themes.items():
        _, bpm, color = _MOODS[mood]
        total = sum(seconds for _, seconds in parts)
        strength = sum(c.intensity * seconds for c, seconds in parts) / total
        texture = "minimal, spacious" if strength < 2.5 else "building, layered" if strength >= 4 else "restrained"
        briefs = dict.fromkeys(" ".join(c.brief.split()) for c, _ in parts if c.brief)
        tags = (
            f"original instrumental film score, no vocals, recurring piano and string motif, "
            f"dialogue-friendly underscore, {color}, {texture}, "
            + ", ".join(briefs)[:320]
        ).rstrip(", ")
        # Render tail handles for overlap and codec rounding. Calling the
        # existing graph builder also keeps the checkpoint basename in sync.
        graph = build_acestep_15_bgm_graph(
            tags_prompt=tags, bpm=bpm, seed=seed,
            duration_seconds=max(8, min(total, _THEME_SECONDS) + 2),
            filename_prefix="score",
        )
        key = keys[1 if mood in ("somber", "suspense", "action") else 0]
        for node in ("2", "3"):
            graph[node]["inputs"]["keyscale"] = key
        graphs[mood] = graph

    passages = []
    cursor = dict.fromkeys(themes, 0)
    for run in runs:
        if run.mood == "silence":
            passages.append(run)
            continue
        remaining = run.seconds
        while remaining:
            length = min(remaining, _THEME_SECONDS)
            offset = cursor[run.mood]
            if offset + length > _THEME_SECONDS:
                offset = 0
            passages.append(_Passage(run.mood, length, offset))
            cursor[run.mood] = offset + length
            remaining -= length
    return passages, graphs


def _valid_pcm(path: Path, seconds: int) -> bool:
    """A cached theme must have its declared samples and some audible signal."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        with wave.open(str(path), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) != (
                _RATE, 2, 2, seconds * _RATE,
            ):
                return False
            audible = False
            for _ in range(seconds):
                data = wav.readframes(_RATE)
                if len(data) != 4 * _RATE:
                    return False
                if not audible:
                    audible = any(abs(x) > 32 for x in memoryview(data).cast("h")[::97])
            return audible
    except (OSError, EOFError, wave.Error):
        return False


def _theme(task: Any, comfy: Any, ffmpeg: str, pack: dict, graph: dict, title: str,
           target: Path, seconds: int) -> None:
    # Both the native SaveAudio output and the downloaded copy are disposable.
    # Keeping the temporary WAV on the cache volume makes publication atomic.
    with (
        tempfile.TemporaryDirectory(dir=comfy.io_out_dir, prefix="drama-score-") as out,
        tempfile.TemporaryDirectory(dir=target.parent, prefix="theme-") as folder,
    ):
        tmp = Path(folder)
        graph["7"]["inputs"]["filename_prefix"] = f"{Path(out).name}/score"
        outputs = comfy._execute_single_prompt(
            task, pack, graph, segment_label=title, save_to_store=False, output_dir=tmp,
            progress_range=(task.progress, task.progress),
        )
        task.check()
        audio = [Path(v["path"]) for v in outputs if v.get("type") == "output"
                 and str(v.get("path", "")).lower().endswith((".flac", ".wav"))]
        if (len(audio) != 1 or audio[0].is_symlink() or not audio[0].is_file()
                or audio[0].resolve().parent != tmp.resolve() or not audio[0].stat().st_size):
            raise RuntimeError(f"{title} 未返回有效音乐，已保留拍摄素材")
        normalized = tmp / "normalized.wav"
        _run_ffmpeg_command([
            ffmpeg, "-nostdin", "-v", "error", "-xerror", "-n", "-i", str(audio[0]),
            "-map", "0:a:0", "-map_metadata", "-1", "-af",
            f"loudnorm=I=-18:TP=-4:LRA=10,aresample={_RATE},atrim=end_sample={seconds * _RATE}",
            "-ar", str(_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(normalized),
        ], task, tmp / "level.log")
        task.check()
        if not _valid_pcm(normalized, seconds):
            raise RuntimeError(f"{title} 音乐静音或长度不足，请重试配乐")
        normalized.replace(target)


def _assemble(task: Any, ffmpeg: str, passages: list[_Passage], sources: dict[str, Path], work: Path) -> Path:
    """Overlap outgoing tails, never shorten the edit or bleed through written rests."""
    args = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-y"]
    filters = []
    inputs = 0
    previous_tail = 0
    for i, part in enumerate(passages):
        following = passages[i + 1].mood if i + 1 < len(passages) else "silence"
        tail = 0
        if part.mood == "silence":
            source = f"anullsrc=r={_RATE}:cl=stereo,"
        else:
            if following != "silence":
                tail = 4800 if following == "action" else 19200
            args.extend(["-ss", str(part.offset), "-i", str(sources[part.mood])])
            source = f"[{inputs}:a:0]"
            inputs += 1
        end = part.seconds * _RATE + tail
        chain = f"{source}atrim=end_sample={end},asetpts=N/SR/TB,aformat=sample_fmts=fltp"
        if part.mood != "silence":
            if not previous_tail:
                chain += ",afade=t=in:ns=5760"
            if not tail:
                fade = min(end // 3, 38400 if i == len(passages) - 1 else 7200)
                chain += f",afade=t=out:ss={end - fade}:ns={fade}"
        filters.append(chain + ("[p0]" if i == 0 else "[next]"))
        if i:
            transition = (f"acrossfade=ns={previous_tail}:c1=qsin:c2=qsin"
                          if previous_tail else "concat=n=2:v=0:a=1")
            filters.append(f"[p{i - 1}][next]{transition}[p{i}]")
        previous_tail = tail
    target = work / "drama-score.wav"
    duration = sum(p.seconds for p in passages)
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        tmp = Path(scratch)
        merged = tmp / "score.wav"
        _run_ffmpeg_command([
            *args, "-filter_complex", ";".join(filters), "-map", f"[p{len(passages) - 1}]",
            "-ar", str(_RATE), "-ac", "2", "-c:a", "pcm_s16le", "-t", str(duration), str(merged),
        ], task, tmp / "join.log")
        task.check()
        if not _valid_pcm(merged, duration):
            raise RuntimeError("配乐静音或时长与剪辑不符，已保留原声")
        merged.replace(target)
    return target


def colabone_drama_score(task: Any, comfy: Any, ffmpeg: str, spec: ColabOneShortDramaSpec,
                         cache: Path, work: Path, *, hf_token: str = "") -> Path:
    """Produce only the 48 kHz stereo PCM music stem. Never touch H3's sound."""
    task.check()
    passages, graphs = _plan(spec)
    pack = {
        "id": "short-drama-score", "name": "短剧片场 · ACE-Step 1.5 配乐",
        "models": [dict(_MODEL)], "custom_nodes": [], "pip_packages": [], "node_patches": [],
        "min_vram_mib": 12288, "min_disk_mib": _MODEL["size"] // 1024**2 + 2048,
    }
    if cache.is_symlink():
        raise RuntimeError("配乐缓存目录不合法")
    cache.mkdir(exist_ok=True)
    prepared = False
    sources = {}
    for index, (mood, graph) in enumerate(graphs.items(), 1):
        task.check()
        key = json.dumps([COLABONE_DRAMA_SCORE_REVISION, spec.project_id, graph], sort_keys=True)
        path = cache / (hashlib.sha256(key.encode()).hexdigest() + ".wav")
        sources[mood] = path
        seconds = int(graph["4"]["inputs"]["seconds"]) - 1
        title = f"配乐 {index}/{len(graphs)} · {_MOODS[mood][0]}"
        if _valid_pcm(path, seconds):
            path.touch()
            task.note(f"{title} · 沿用已制作的音乐")
            continue
        task.update(message=title)
        if not prepared:
            # Skip both model loading and GPU evacuation on an unchanged final.
            if comfy.is_running():
                comfy.free_memory(unload_models=True, release_tts_warm=False)
            comfy.ensure_template_ready(task, pack, hf_token=hf_token, progress_range=(task.progress, task.progress))
            prepared = True
        task.check()
        _theme(task, comfy, ffmpeg, pack, graph, title, path, seconds)
    task.check()
    task.update(message="正在衔接配乐与留白")
    return _assemble(task, ffmpeg, passages, sources, work)
