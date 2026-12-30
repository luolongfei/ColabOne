"""GPU adapters loaded exclusively inside the isolated visual worker process.

Upstream implementations and their notices remain in the pinned source checkout.
Only explicit synthetic sessions may use the controller's test renderer.
"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any


class ColabOneFlashHeadBackend:
    def __init__(self, args: Any) -> None:
        import numpy as np
        from flash_head import inference
        self.args = args
        self.inference = inference
        self.pipeline = inference.get_pipeline(1, args.model_dir, "lite",
                                               str(Path(args.model_dir) / "wav2vec2"))
        self.params = inference.get_infer_params()
        if args.fps != int(self.params["tgt_fps"]):
            raise ValueError("FlashHead requires its native 25 FPS audio timeline")
        self.motion_frames = int(self.params["motion_frames_num"])
        self.audio_window_frames = int(self.params["frame_num"]) - self.motion_frames
        self.history = np.zeros(int(self.params["cached_audio_duration"]) * 16000, dtype=np.float32)
        self.epoch = None
        self._reset()
        # The upstream Lite pipeline lazily compiles CUDA graphs. Compile both
        # a full window and the partial-window conditioning before readiness.
        for count in (self.audio_window_frames, 7):
            self.render(bytes(count * 24000 // args.fps * 2), [], count=count, epoch=0)
        self._reset()
        self.epoch = None

    def _reset(self) -> None:
        # Keep the model's native canvas on its VAE grid; the transport canvas
        # may be larger and is resized only after real inference.
        width = min(512, self.args.width)
        width = max(32, width // 32 * 32)
        height = max(32, round(width * self.args.height / self.args.width / 32) * 32)
        self.pipeline.prepare_params(self.args.portrait, (height, width),
                                     int(self.params["frame_num"]), self.motion_frames,
                                     int(self.params["sample_steps"]), seed=42,
                                     shift=float(self.params["sample_shift"]),
                                     color_correction_strength=float(self.params["color_correction_strength"]),
                                     use_face_crop=False)
        self.history.fill(0)

    def render(self, pcm: bytes, frames: list[bytes], *, count: int, epoch: int) -> list[bytes]:
        import numpy as np
        import torch
        import librosa
        if self.epoch is not None and self.epoch != epoch:
            self._reset()
        self.epoch = epoch
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        audio = librosa.resample(audio, orig_sr=24000, target_sr=16000) if len(audio) else np.zeros(0)
        needed = self.audio_window_frames * 16000 // self.args.fps
        if len(audio) > needed or count > self.audio_window_frames:
            raise ValueError("FlashHead audio window too large")
        actual_samples = round(count * 16000 / self.args.fps)
        actual = np.pad(audio[:actual_samples], (0, max(0, actual_samples - len(audio))))
        previous_history = self.history
        audio = np.pad(audio, (0, needed - len(audio)))
        self.history = np.concatenate((self.history[needed:], audio)).astype(np.float32)
        end = int(self.params["cached_audio_duration"]) * self.args.fps
        with torch.inference_mode():
            emb = self.inference.get_audio_embedding(self.pipeline, self.history,
                                                     end - int(self.params["frame_num"]), end)
            video = self.inference.run_pipeline(self.pipeline, emb)
            if count < self.audio_window_frames:
                # Discard padded future frames without advancing recurrent state.
                conditioning = video[count:count + self.motion_frames].permute(3, 0, 1, 2).unsqueeze(0)
                conditioning = (conditioning / 127.5 - 1).to(self.pipeline.param_dtype)
                self.pipeline.latent_motion_frames = self.pipeline.vae.encode(conditioning)
                self.history = np.concatenate((previous_history[actual_samples:], actual)).astype(np.float32)
            result = video[self.motion_frames:].to(dtype=torch.uint8).cpu().numpy()
        if len(result) < count:
            raise RuntimeError("FlashHead produced fewer frames than requested")
        return [_colabone_rgb_bytes(frame, self.args) for frame in result[:count]]


class ColabOneMuseTalkBackend:
    audio_window_frames = 8

    def __init__(self, args: Any) -> None:
        import torch
        import numpy as np
        import sys
        # The pinned detector resolves its own submodules as face_detection.*.
        sys.path.insert(0, str(Path(args.source_dir) / "musetalk" / "utils"))
        from face_detection import FaceAlignment, LandmarksType
        from musetalk.utils.utils import load_all_model
        from musetalk.utils.face_parsing import FaceParsing
        from musetalk.utils.audio_processor import AudioProcessor
        from transformers import WhisperModel
        self.args = args
        self.device = torch.device("cuda")
        model = Path(args.model_dir)
        self.vae, self.unet, self.pe = load_all_model(
            unet_model_path=str(model / "musetalkV15/unet.pth"),
            unet_config=str(model / "musetalkV15/musetalk.json"),
            vae_type=str(model / "sd-vae"), device=self.device)
        self.vae.vae = self.vae.vae.half().to(self.device).eval()
        self.unet.model = self.unet.model.half().to(self.device).eval()
        self.pe = self.pe.half().to(self.device)
        self.audio = AudioProcessor(str(model / "whisper"))
        self.whisper = WhisperModel.from_pretrained(str(model / "whisper"), local_files_only=True).half().to(self.device).eval()
        self.face = FaceAlignment(LandmarksType._2D, flip_input=False, device="cuda")
        self.parsing = FaceParsing(left_cheek_width=90, right_cheek_width=90)
        self.timesteps = torch.tensor([0], device=self.device)
        self.cache: OrderedDict = OrderedDict()
        self.history = np.zeros(16000, dtype=np.float32)
        self.epoch = None

    def _material(self, raw: bytes):
        import numpy as np
        import cv2
        from musetalk.utils.blending import get_image_prepare_material
        key = hashlib.sha256(raw).digest()
        cached = self.cache.get(key)
        if cached is not None:
            self.cache.move_to_end(key)
            return cached
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(self.args.height, self.args.width, 3)[:, :, ::-1].copy()
        bbox = self.face.get_detections_for_batch(np.asarray([frame]))[0]
        if bbox is None:
            # Gracefully cache a missed-face sentinel so a single side-profile/blurred action
            # frame passes through instead of crashing the resident worker process.
            self.cache[key] = None
            while len(self.cache) > 96:
                self.cache.popitem(last=False)
            return None
        x1, y1, x2, y2 = [int(v) for v in bbox]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(self.args.width, x2), min(self.args.height, y2 + 10)
        if x2 <= x1 or y2 <= y1:
            self.cache[key] = None
            while len(self.cache) > 96:
                self.cache.popitem(last=False)
            return None
        bbox = [x1, y1, x2, y2]
        crop = cv2.resize(frame[y1:y2, x1:x2], (256, 256), interpolation=cv2.INTER_LANCZOS4)
        latent = self.vae.get_latents_for_unet(crop).cpu()
        mask, crop_box = get_image_prepare_material(frame, bbox, fp=self.parsing, mode="jaw")
        value = (frame, bbox, latent, mask, crop_box)
        self.cache[key] = value
        while len(self.cache) > 96:
            self.cache.popitem(last=False)
        return value

    def render(self, pcm: bytes, frames: list[bytes], *, count: int, epoch: int) -> list[bytes]:
        import numpy as np
        import torch
        import librosa
        import cv2
        from musetalk.utils.blending import get_image_blending
        if len(frames) != count:
            raise ValueError("MuseTalk requires one action frame per output frame")
        if self.epoch != epoch:
            self.history.fill(0)
            self.epoch = epoch
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        audio = librosa.resample(audio, orig_sr=24000, target_sr=16000) if len(audio) else np.zeros(0)
        needed = round(count * 16000 / self.args.fps)
        audio = np.pad(audio[:needed], (0, max(0, needed - len(audio))))
        context = np.concatenate((self.history, audio)).astype(np.float32)
        self.history = context[-16000:]
        with torch.inference_mode():
            features = self.audio.feature_extractor(context, return_tensors="pt", sampling_rate=16000).input_features.half()
            chunks = self.audio.get_whisper_chunk([features], self.device, torch.float16,
                                                 self.whisper, len(context), fps=self.args.fps)[-count:]
            materials = [self._material(frame) for frame in frames]
            valid_indices = [i for i, m in enumerate(materials) if m is not None]
            if not valid_indices:
                return list(frames)
            valid_materials = [materials[i] for i in valid_indices]
            latents = torch.cat([m[2] for m in valid_materials]).to(self.device, dtype=torch.float16)
            valid_chunks = chunks[valid_indices].to(self.device)
            predicted = self.unet.model(latents, self.timesteps,
                                        encoder_hidden_states=self.pe(valid_chunks)).sample
            faces = self.vae.decode_latents(predicted.to(self.vae.vae.dtype))
            result = list(frames)
            for idx, face, (frame, bbox, _, mask, crop_box) in zip(valid_indices, faces, valid_materials):
                x1, y1, x2, y2 = bbox
                face = cv2.resize(face.astype(np.uint8), (x2 - x1, y2 - y1))
                blended = get_image_blending(frame.copy(), face, bbox, mask, crop_box)
                result[idx] = blended[:, :, ::-1].copy().tobytes()
            return result


class ColabOnePersonaLiveBackend:
    audio_window_frames = 4

    def __init__(self, args: Any) -> None:
        import torch
        from PIL import Image, ImageOps
        from omegaconf import OmegaConf
        from src.wrapper import PersonaLive
        self.args = args
        cfg = OmegaConf.load("configs/prompts/personalive_online.yaml")
        weights = Path(args.model_dir) / "pretrained_weights"
        for key in list(cfg.keys()):
            value = cfg[key]
            if isinstance(value, str) and value.startswith("./pretrained_weights/"):
                cfg[key] = str(weights / value.removeprefix("./pretrained_weights/"))
        cfg.width = cfg.reference_image_width = 512
        cfg.height = cfg.reference_image_height = 512
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", encoding="utf-8") as config_file:
            OmegaConf.save(cfg, config_file)
            config_file.flush()
            self.pipeline = PersonaLive(SimpleNamespace(config_path=config_file.name), torch.device("cuda"))
        with Image.open(args.portrait) as raw_portrait:
            portrait = ImageOps.fit(
                ImageOps.exif_transpose(raw_portrait).convert("RGB"),
                (args.width, args.height),
            )
        self.portrait, self.content_box = _colabone_persona_canvas(portrait)
        self.pipeline.fuse_reference(self.portrait)
        self.epoch = None

    def render(self, pcm: bytes, frames: list[bytes], *, count: int, epoch: int) -> list[bytes]:
        import numpy as np
        import torch
        from PIL import Image
        if len(frames) != count or not 0 < count <= 4:
            raise ValueError("PersonaLive requires one driving frame per output frame")
        if self.epoch is not None and self.epoch != epoch:
            self.pipeline.reset()
            self.pipeline.fuse_reference(self.portrait)
        self.epoch = epoch
        padded = frames + [frames[-1]] * (4 - count)
        images = np.stack([np.asarray(_colabone_persona_canvas(
            Image.frombytes("RGB", (self.args.width, self.args.height), frame))[0]) for frame in padded])
        images = torch.from_numpy(images).to("cuda").float().permute(0, 3, 1, 2) / 127.5 - 1
        with torch.inference_mode():
            result = self.pipeline.process_input(images)
        return [_colabone_rgb_bytes(np.asarray(Image.fromarray(
            (frame * 255).clip(0, 255).astype(np.uint8)).crop(self.content_box)), self.args)
            for frame in result[:count]]


def _colabone_persona_canvas(image: Any):
    """Fit the square native canvas without stretching portrait geometry."""
    from PIL import Image, ImageOps
    fitted = ImageOps.contain(image, (512, 512), method=Image.Resampling.LANCZOS)
    left, top = (512 - fitted.width) // 2, (512 - fitted.height) // 2
    canvas = Image.new("RGB", (512, 512))
    canvas.paste(fitted, (left, top))
    return canvas, (left, top, left + fitted.width, top + fitted.height)


def _colabone_rgb_bytes(frame: Any, args: Any) -> bytes:
    import numpy as np
    from PIL import Image, ImageOps
    image = Image.fromarray(np.asarray(frame, dtype=np.uint8), "RGB")
    return ImageOps.fit(image, (args.width, args.height), method=Image.Resampling.LANCZOS).tobytes()


def create_colabone_visual_backend(args: Any):
    if args.engine == "avatar_mini":
        from live_avatar_mini import ColabOneAvatarMiniBackend
        return ColabOneAvatarMiniBackend(args)
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("真实视觉推理需要 CUDA GPU")
    torch.set_grad_enabled(False)
    backends = {"flashhead_lite": ColabOneFlashHeadBackend, "musetalk_bank": ColabOneMuseTalkBackend,
                "personalive_dance": ColabOnePersonaLiveBackend}
    return backends[args.engine](args)
