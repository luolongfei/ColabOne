"""Remote-only Avatar-Mini worker with a private, owned SGLang service.

The service and its scheduler inherit the resident worker's process group, so
stopping a session kills only its inference processes, never the GPU allocation.
"""
from __future__ import annotations

from pathlib import Path
import os
import socket
import subprocess
import sys
import time
import urllib.request


def colabone_avatar_prompt(description: str, *, portrait_reference: bool = False) -> str:
    if not description.strip() or len(description) > 2000:
        raise ValueError("请填写 Avatar-Mini 人像与场景描述")
    reference = ("<Image1> is the original portrait, used as a persistent identity and scene reference."
                 if portrait_reference else "None.")
    retention = ("Retain the face, hairstyle, clothing and background from <Image1>."
                 if portrait_reference else "None.")
    return f"""Multimodal Input Description
{reference}
Visual Style
Natural photorealistic live presenter video, consistent lighting and colors.
Static Description
{description.strip()}
Retention Analysis
{retention}
Shot Overview
A continuous locked camera shot with the same composition as the initial portrait.
Dynamic Description
The presenter speaks naturally with mouth movements driven by the supplied audio,
subtle blinking and gentle head motion. Preserve facial identity, clothing, scene
geometry and lighting throughout. Hands remain relaxed. Natural brief pauses.
Frame Overlays
None."""


class ColabOneAvatarMiniBackend:
    audio_window_frames = 12

    def __init__(self, args):
        import msgspec
        from websockets.sync.client import connect
        self.args = args
        if args.fps != 24 or (args.width, args.height) not in ((480, 864), (512, 896)):
            raise ValueError("Avatar-Mini requires a supported native 24 FPS canvas")
        self.prompt = colabone_avatar_prompt(args.avatar_mini_description, portrait_reference=args.width == 480)
        self.codec = msgspec.msgpack
        self.index = 0
        self.ws = None
        self.proc = None
        # Choose an unused loopback port; no shared public inference endpoint.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        command = [str(Path(sys.executable).parent / "sglang"), "serve",
                   "--model-path", args.model_dir, "--model-variant", "avatar-mini",
                   "--num-gpus", "1", "--attention-backend", "torch_sdpa",
                   "--warmup-mode", "off", "--async-output-save",
                   "--host", "127.0.0.1", "--port", str(port)]
        env = os.environ.copy()
        env.setdefault("COLABONE_AVATAR_STATIC_CAPTION_CACHE", "1")
        env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
        self.proc = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                     stdout=sys.stderr, stderr=sys.stderr, env=env)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    raise RuntimeError("Avatar-Mini inference service exited during startup")
                try:
                    with opener.open(f"http://127.0.0.1:{port}/health", timeout=2) as response:
                        if response.status == 200:
                            break
                except (OSError, TimeoutError):
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError("Avatar-Mini inference service startup timed out")
            self.ws = connect(f"ws://127.0.0.1:{port}/v1/realtime_video/generate", proxy=None,
                              compression=None, max_size=32 * 1024**2,
                              open_timeout=10, close_timeout=2, ping_timeout=180)
            self.ws.send(self.codec.encode({"type": "init", "prompt": self.prompt,
                "first_frame": Path(args.portrait).read_bytes(), "seed": 42, "quality": "high",
                "condition_inputs": {"size": f"{args.width}x{args.height}",
                                     "colabone_refiner_feedback": True,
                                     "colabone_portrait_reference": args.width == 480},
                "realtime_output_format": "raw"}))
            # Validate real inference and initialize its causal state before readiness.
            for _ in range(10):
                self.render(bytes(24000), [], count=12, epoch=0)
        except BaseException:
            self.close()
            raise

    def render(self, pcm: bytes, frames: list[bytes], *, count: int, epoch: int) -> list[bytes]:
        # Epochs invalidate playback, not the continuous model state. Each call
        # consumes exactly half a second including deliberate silence padding.
        if count != 12 or len(pcm) != 24000 or frames:
            raise ValueError("Avatar-Mini requires exactly 12 frames / 12000 PCM16 samples")
        self.ws.send(self.codec.encode({"type": "event", "kind": "audio",
            "event_id": self.index, "payload": {"pcm": pcm}}))
        deadline = time.monotonic() + 90
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Avatar-Mini chunk timed out")
            message = self.codec.decode(self.ws.recv(timeout=remaining))
            kind = message.get("type")
            if kind == "error":
                raise RuntimeError("Avatar-Mini: " + str(message.get("content", "inference error")))
            if kind not in ("frame_batch_header", "frame_batch"):
                continue
            payload = (self.ws.recv(timeout=max(.001, deadline - time.monotonic()))
                       if kind == "frame_batch_header" else message["payload"])
            expected = 13 if self.index == 0 else 12
            frame_size = self.args.width * self.args.height * 3
            if (message.get("chunk_index") != self.index or message.get("num_frames") != expected
                    or message.get("encoding") != "raw" or message.get("format") != "rgb24"
                    or not isinstance(payload, bytes) or len(payload) != frame_size * expected):
                raise RuntimeError("Avatar-Mini returned invalid or reordered frames")
            self.index += 1
            # First packet has a one-frame portrait lead-in, not an audio frame.
            if expected == 13:
                payload = payload[frame_size:]
            return [payload[i:i + frame_size] for i in range(0, len(payload), frame_size)]

    def close(self):
        ws = self.ws
        self.ws = None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        proc = self.proc
        self.proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except OSError:
                    pass
            except OSError:
                pass
