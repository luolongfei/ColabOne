"""Mix one continuous score against the unscored H3 timeline, without re-encoding video."""

from __future__ import annotations

import math
import re
import sys
import wave
from array import array
from pathlib import Path
from typing import Any

from common.comfyui import ColabOneShortDramaSpec
from server.digital_human import _run_ffmpeg_command


_BLOCKS = 50  # 20 ms per control point
_RATE = 12000
_ENVELOPE_RATE = 1000
_LEVEL_DB = (-5.0, -2.5, 0.0, 1.5, 3.0)


def _analyse(task: Any, ffmpeg: str, source: Path, work: Path, *, speech: bool) -> tuple[float, list[float]]:
    """Read gated programme loudness and, on the dialogue track, speech-band power."""
    name = "scene" if speech else "score"
    log = work / f"{name}-loudness.log"
    pcm = work / "speech.s16"
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-v", "info", "-y", "-i", str(source),
           "-map", "0:a:0", "-af", "ebur128=framelog=verbose", "-f", "null", "-"]
    if speech:
        cmd += ["-map", "0:a:0", "-af", "highpass=f=120,lowpass=f=4600", "-ac", "1",
                "-ar", str(_RATE), "-f", "s16le", str(pcm)]
    _run_ffmpeg_command(cmd, task, log)
    measured = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?)\s+LUFS", log.read_text(errors="replace"))
    if not measured:
        raise RuntimeError("未能读取短剧音轨响度")
    levels = []
    if speech:
        with pcm.open("rb") as stream:
            while chunk := stream.read(2 * (_RATE // _BLOCKS)):
                if len(levels) % 500 == 0:
                    task.check()
                samples = array("h", chunk)
                if sys.byteorder == "big":
                    samples.byteswap()
                power = sum(v * v for v in samples) / (len(samples) * 32768**2)
                levels.append(10.0 * math.log10(max(1e-10, power)))
        pcm.unlink()
    return float(measured[-1]), levels


def _activity(spec: ColabOneShortDramaSpec, levels: list[float]) -> list[float]:
    # A joint H3 track includes gunshots and room sound. Gate the detector by
    # the script (also covers voice-over), then follow the actual performance.
    masks = [0.0] * (sum(s.duration_seconds for s in spec.shots) * _BLOCKS)
    start = 0
    for shot in spec.shots:
        stop = start + shot.duration_seconds * _BLOCKS
        if shot.dialogues:
            local = levels[start:stop]
            local_db = sorted(local)
            peak = local_db[int(len(local) * .88)] if local else -100
            # Keep a second, quieter reply audible even after a nearby shout.
            # A high ambient bed raises the threshold, but never above -34 dB.
            noise = local_db[int(len(local) * .10)] if local else -100
            floor = min(-34, max(-54, min(-42, peak - 24), noise + 6))
            # Require 60 ms of activity in 100 ms to reject isolated transients.
            voiced = [x >= floor for x in local]
            for i, present in enumerate(voiced):
                if present and sum(voiced[max(0, i-2):i+3]) >= 3:
                    masks[start+i] = 1.0
        start = stop
    # Look ahead 120 ms so even the first consonant is unobscured. Hold
    # across punctuation, then restore the score over a further 520 ms.
    # Join short breaks within a phrase instead of pumping at word boundaries.
    previous = -100
    for i, active in enumerate(masks):
        if active:
            if i - previous <= 39:
                masks[previous:i] = [1.0] * (i-previous)
            previous = i
    last = -100
    for i, active in enumerate(masks):
        if active:
            last = i
        elif i - last < 46:
            masks[i] = min(1.0, (46 - (i - last)) / 26)
    for i in range(len(masks) - 2, -1, -1):
        masks[i] = max(masks[i], masks[i+1] - 1/6)
    return masks


def _envelope(spec: ColabOneShortDramaSpec, levels: list[float]) -> list[float]:
    activity = _activity(spec, levels)
    points = []
    assert spec.score and spec.score.mode == "auto"
    cues = {cue.start: cue for cue in spec.score.cues}
    gain = 1.0
    for index, shot in enumerate(spec.shots, 1):
        if cue := cues.get(index):
            gain = 0.0 if cue.mood == "silence" else 10 ** (_LEVEL_DB[cue.intensity-1] / 20)
        points.extend([gain] * (shot.duration_seconds * _BLOCKS))
    # Smooth changes of intensity, but never bleed into a deliberate rest.
    for positions, step in ((range(1, len(points)), -1), (range(len(points)-2, -1, -1), 1)):
        for i in positions:
            points[i] = min(points[i], points[i+step] + .08)
    return [level * 10 ** (-10.0 * active / 20) for level, active in zip(points, activity, strict=True)]


def _write_envelope(path: Path, gains: list[float]) -> None:
    # Keep headroom for positive cue gain. The mixer restores the factor of two.
    scale = _ENVELOPE_RATE // _BLOCKS
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, _ENVELOPE_RATE, 0, "NONE", "not compressed"))
        values = array("h")
        for a, b in zip(gains, gains[1:] + [gains[-1]], strict=True):
            values.extend(round(16384 * (a + (b-a)*j/scale)) for j in range(scale))
        if sys.byteorder == "big":
            values.byteswap()
        out.writeframes(values.tobytes())


def colabone_drama_mix(task: Any, ffmpeg: str, source: Path, music: Path, dst: Path,
                       spec: ColabOneShortDramaSpec, work: Path) -> None:
    """Leave the dry caches pristine. Only the music follows the dialogue envelope."""
    task.check()
    duration = sum(shot.duration_seconds for shot in spec.shots)
    dry_lufs, levels = _analyse(task, ffmpeg, source, work, speech=True)
    music_lufs, _ = _analyse(task, ffmpeg, music, work, speech=False)
    if music_lufs <= -65:
        raise RuntimeError("配乐音轨接近无声，请重新生成配乐")
    if len(levels) < duration * _BLOCKS - 3:
        raise RuntimeError("原声音轨不完整，无法自动混音")
    envelope = work / "music-envelope.wav"
    _write_envelope(envelope, _envelope(spec, levels))
    # Gated LUFS is robust to intentional music stops. Bound correction so
    # silence and whispers cannot turn into full-volume background noise.
    dry_gain = 0 if dry_lufs < -48 else min(6., max(-6., -16 - dry_lufs))
    music_gain = min(16., max(-20., -22 - music_lufs))
    task.note("对白自动闪避 · 提前 120 毫秒压低配乐，停顿后平滑恢复")
    fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS"
    # Pad the limiter for its 5 ms lookahead and discard those latency samples.
    # This also works with Colab builds predating alimiter's latency option.
    filters = (
        f"[0:a:0]{fmt},volume={dry_gain:.3f}dB,apad=whole_len={duration*48000},atrim=end_sample={duration*48000}[scene];"
        f"[1:a:0]{fmt},volume={music_gain:.3f}dB,afade=t=in:d=0.06,"
        f"afade=t=out:st={duration-.20:.3f}:d=0.2[bed];"
        "[2:a:0]aresample=48000,pan=stereo|c0=c0|c1=c0,volume=2[control];"
        "[bed][control]amultiply[score];"
        "[scene][score]amix=inputs=2:duration=first:normalize=0:dropout_transition=0,"
        "apad=pad_len=240,alimiter=limit=0.84:attack=5:release=100:level=0,"
        f"atrim=start_sample=239:end_sample={duration*48000+239},asetpts=PTS-STARTPTS[master]"
    )
    task.check()
    _run_ffmpeg_command([
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-i", str(music), "-i", str(envelope), "-filter_complex", filters,
        "-map", "0:v:0", "-map", "[master]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
        "-ar", "48000", "-ac", "2", "-t", str(duration), "-movflags", "+faststart", str(dst),
    ], task, work / "master.log")
    task.check()
