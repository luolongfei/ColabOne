"""Data-only ComfyUI workflow schemas and pure helpers shared by desktop and remote."""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import PurePosixPath
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    field_validator,
    model_validator,
)

from common.public_api import (
    public_origin as _normalize_domain,
    tunnel_token as _extract_tunnel_token,
)

MAX_WORKFLOW_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_WORKFLOW_NESTING_DEPTH = 32
MAX_OUTPUT_BYTES = 512 * 1024 * 1024  # 512 MiB
MAX_IMAGE_INPUT_BYTES = 16 * 1024 * 1024  # 16 MiB
MAX_AUDIO_INPUT_BYTES = 64 * 1024 * 1024  # 64 MiB
MAX_FONT_INPUT_BYTES = 24 * 1024 * 1024  # 24 MiB
MAX_MEDIA_EXTRACT_INPUT_BYTES = 512 * 1024 * 1024  # 512 MiB
MAX_MEDIA_EXTRACT_CHUNK_BYTES = 6 * 1024 * 1024  # 6 MiB per chunk (4 MiB raw default)
MAX_OVERRIDE_STRING_LENGTH = 200_000

ALLOWED_OUTPUT_MIME: dict[str, tuple[Literal["image", "video", "audio", "subtitle"], str]] = {
    "png": ("image", "image/png"),
    "jpg": ("image", "image/jpeg"),
    "jpeg": ("image", "image/jpeg"),
    "webp": ("image", "image/webp"),
    "gif": ("image", "image/gif"),
    "mp4": ("video", "video/mp4"),
    "webm": ("video", "video/webm"),
    "wav": ("audio", "audio/wav"),
    "mp3": ("audio", "audio/mpeg"),
    "flac": ("audio", "audio/flac"),
    "srt": ("subtitle", "application/x-subrip"),
    "ass": ("subtitle", "text/x-ssa"),
}

FONT_INPUT_EXTENSIONS: frozenset[str] = frozenset({"ttf", "otf"})

ALLOWED_INPUT_EXTENSIONS: set[str] = {
    "png",
    "jpg",
    "jpeg",
    "webp",
    "wav",
    "mp3",
    "flac",
    "ogg",
    "m4a",
    "ttf",
    "otf",
}


def is_valid_colabone_font_bytes(data: bytes, ext: str) -> bool:
    """Verify SFNT (TrueType / OpenType) header magic bytes and table count."""
    if len(data) < 12:
        return False
    tag = data[:4]
    norm = ext.lstrip(".").lower()
    if norm == "otf":
        if tag != b"OTTO":
            return False
    elif norm == "ttf":
        if tag not in (b"\x00\x01\x00\x00", b"true", b"typ1"):
            return False
    else:
        return False
    num_tables = int.from_bytes(data[4:6], "big")
    return 1 <= num_tables <= 128 and len(data) >= 12 + num_tables * 16

ALLOWED_VIDEO_INPUT_EXTENSIONS: set[str] = {
    "mp4",
    "mov",
    "mkv",
    "webm",
    "m4v",
}

ALLOWED_AUDIO_EXTRACT_INPUT_EXTENSIONS: set[str] = {
    "wav",
    "mp3",
    "flac",
    "ogg",
    "m4a",
    "mp4",
    "mov",
    "mkv",
    "webm",
    "m4v",
}

ALLOWED_MODEL_TARGET_DIRS: tuple[str, ...] = (
    "checkpoints",
    "diffusion_models",
    "loras",
    "vae",
    "text_encoders",
    "clip_vision",
    "wav2vec2",
    "controlnet",
    "upscale_models",
    "audio_encoders",
)

_MAX_WORKFLOW_NODES = 500
_MAX_AUTO_FIELDS = 32
_NODE_ID_RE = re.compile(r"^[a-zA-Z0-9_:-]{1,80}$", re.ASCII)
_WORKFLOW_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$", re.ASCII)
_REPO_SLUG_RE = re.compile(r"^[\w.-]+/[\w.-]+$", re.ASCII)
_GITHUB_REPO_RE = re.compile(
    r"^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", re.ASCII
)
_ASSET_ID_RE = re.compile(r"^[a-f0-9]{32}$", re.ASCII)
_PIP_PKG_RE = re.compile(
    r"^(?!.*--)(?!.*\s-)[A-Za-z0-9][A-Za-z0-9._\-\[\],<>=!~ ]{0,199}$",
    re.ASCII,
)
COMFY_MODEL_EXTENSIONS: tuple[str, ...] = (
    ".safetensors",
    ".gguf",
    ".ckpt",
    ".pt",
    ".pth",
    ".bin",
    ".onnx",
    ".sft",
)
_COMFY_MODEL_EXTENSIONS = COMFY_MODEL_EXTENSIONS


def _validate_safe_node_name(value: str) -> str:
    name = value.strip()
    if (
        not name
        or name.startswith(".")
        or name in (".", "..")
        or ".." in name
        or "/" in name
        or "\\" in name
        or ":" in name
        or "\x00" in name
    ):
        raise ValueError("自定义节点名称不合法")
    return name


def _validate_pip_packages(value: list[str]) -> list[str]:
    cleaned: list[str] = []
    for item in value:
        pkg = item.strip()
        if (
            not pkg
            or pkg.startswith("-")
            or "://" in pkg
            or ".." in pkg
            or not _PIP_PKG_RE.fullmatch(pkg)
        ):
            raise ValueError(f"非法的 pip 依赖声明: {item!r}")
        cleaned.append(pkg)
    return cleaned


def _validate_owner_repo(value: str, message: str = "需要 owner/repository") -> str:
    value = value.strip()
    if not _REPO_SLUG_RE.fullmatch(value) or any(
        part in (".", "..") for part in value.split("/")
    ):
        raise ValueError(message)
    return value


def _validate_github_or_slug(value: str) -> str:
    value = value.strip()
    match = _GITHUB_REPO_RE.fullmatch(value)
    if match:
        owner, repo = match.group(1), match.group(2)
        if owner in (".", "..") or repo in (".", ".."):
            raise ValueError("GitHub 仓库地址不合法")
        return value
    return _validate_owner_repo(value, "需要 https://github.com/owner/repo 或 owner/repo")


def _validate_field_key(key: str) -> tuple[str, str]:
    if not isinstance(key, str) or not key or len(key) > 160 or "." not in key:
        raise ValueError(f"非法字段键: {key!r}")
    node_id, input_name = key.split(".", 1)
    if (
        (node_id != "pipeline" and not _NODE_ID_RE.fullmatch(node_id))
        or not input_name
        or len(input_name) > 80
    ):
        raise ValueError(f"非法字段键: {key!r}")
    return node_id, input_name


def _is_node_link(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], (str, int))
        and not isinstance(value[0], bool)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def _node_sort_key(node_id: str) -> tuple[int, int, str]:
    if node_id.isascii() and node_id.isdigit():
        return (0, int(node_id), node_id)
    return (1, 0, node_id)


def _node_title(node: dict[str, Any], class_type: str) -> str:
    meta = node.get("_meta")
    raw_title = meta.get("title") if isinstance(meta, dict) else None
    if isinstance(raw_title, str) and raw_title.strip():
        return raw_title.strip()
    return class_type


def _trim_label(text: str) -> str:
    return text[:160]


class ComfyNodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    repo: str = Field(min_length=1, max_length=300)
    commit: str = Field(pattern=r"^[a-fA-F0-9]{40}$")
    install_requirements: bool = True

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str) -> str:
        return _validate_safe_node_name(value)

    @field_validator("repo")
    @classmethod
    def valid_repo(cls, value: str) -> str:
        return _validate_github_or_slug(value)


class ComfyNodePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_name: str = Field(min_length=1, max_length=120)
    kind: Literal["wav2vec2_hidden_states_hook"]

    @field_validator("node_name")
    @classmethod
    def safe_node_name(cls, value: str) -> str:
        return _validate_safe_node_name(value)


class ComfyModelRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repo: str
    revision: str = Field(pattern=r"^[a-fA-F0-9]{40}$")
    path: str
    target_dir: Literal[
        "checkpoints",
        "diffusion_models",
        "loras",
        "vae",
        "text_encoders",
        "clip_vision",
        "wav2vec2",
        "controlnet",
        "upscale_models",
        "audio_encoders",
    ]
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    local_name: str = ""

    @field_validator("repo")
    @classmethod
    def valid_repo(cls, value: str) -> str:
        return _validate_owner_repo(value, "需要 Hugging Face 的 owner/repository")

    @field_validator("local_name")
    @classmethod
    def valid_local_name(cls, value: str) -> str:
        clean = str(value or "").strip()
        if not clean:
            return ""
        p = PurePosixPath(clean)
        if (
            clean in (".", "..")
            or clean.startswith(".")
            or "/" in clean
            or "\\" in clean
            or ":" in clean
            or "\x00" in clean
            or len(clean) > 200
            or p.suffix.lower() not in COMFY_MODEL_EXTENSIONS
            or len(clean) <= len(p.suffix)
        ):
            raise ValueError("模型本地文件名不合法")
        return clean

    @field_validator("path")
    @classmethod
    def relative_file(cls, value: str) -> str:
        p = PurePosixPath(value)
        if (
            not value
            or p.is_absolute()
            or ".." in p.parts
            or "." in p.parts
            or any(part.startswith(".") for part in p.parts)
            or ":" in value
            or "\\" in value
            or "\x00" in value
            or value.endswith("/")
            or len(value) > 512
            or p.suffix.lower() not in COMFY_MODEL_EXTENSIONS
            or len(p.name) <= len(p.suffix)
        ):
            raise ValueError("模型文件路径不合法")
        return value

    @field_validator("sha256")
    @classmethod
    def normalize_sha256(cls, value: str) -> str:
        return value.lower()


class ComfyTtsVoicePreset(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=80)
    gender: Literal["female", "male", "neutral"] = "female"
    style: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=240)
    prompt: str = Field(default="", max_length=600)
    preview_text: str = Field(default="", max_length=400)
    speaker_id: str = Field(default="", max_length=64, pattern=r"^(?:[a-zA-Z0-9_-]{1,64})?$")
    seed: int = Field(default=42, ge=0, le=2147483647)

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("内置音色名称不能为空")
        return cleaned


class ComfyTtsEngineSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    repo: str = Field(min_length=1, max_length=300)
    revision: str = Field(pattern=r"^[a-fA-F0-9]{40}$")
    aux_repo: str = Field(default="", max_length=300)
    aux_revision: str = Field(default="", pattern=r"^(?:[a-fA-F0-9]{40})?$")
    custom_voice_repo: str = Field(default="", max_length=300)
    custom_voice_revision: str = Field(default="", pattern=r"^(?:[a-fA-F0-9]{40})?$")
    license: str = Field(default="Apache-2.0", min_length=1, max_length=160)
    commercial_ok: bool = True
    license_notice: str = Field(default="", max_length=600)
    min_vram_mib: int = Field(default=0, ge=0)
    min_disk_mib: int = Field(default=0, ge=0)
    sample_rate: int = Field(default=48000, ge=8000, le=96000)
    max_segment_chars: int = Field(default=120, ge=40, le=1000)
    supports_voice_clone: bool = True
    supports_voice_design: bool = False
    supports_emotion_ref: bool = False
    supports_inline_tags: bool = False
    supports_custom_speakers: bool = False
    pip_packages: list[str] = Field(default_factory=list, max_length=64)
    source_repo: str = Field(default="", max_length=300)
    source_commit: str = Field(default="", pattern=r"^(?:[a-fA-F0-9]{40})?$")
    voice_presets: list[ComfyTtsVoicePreset] = Field(default_factory=list, max_length=48)

    @field_validator("name")
    @classmethod
    def non_blank_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("TTS 引擎名称不能为空")
        return name

    @field_validator("license")
    @classmethod
    def non_blank_license(cls, value: str) -> str:
        lic = value.strip()
        if not lic:
            raise ValueError("许可协议名称不能为空")
        return lic

    @field_validator("repo")
    @classmethod
    def valid_repo(cls, value: str) -> str:
        return _validate_owner_repo(value, "需要 Hugging Face 的 owner/repository")

    @field_validator("aux_repo")
    @classmethod
    def valid_aux_repo(cls, value: str) -> str:
        if not value:
            return ""
        return _validate_owner_repo(value, "需要 Hugging Face 的 owner/repository")

    @field_validator("custom_voice_repo")
    @classmethod
    def valid_custom_voice_repo(cls, value: str) -> str:
        if not value:
            return ""
        return _validate_owner_repo(value, "需要 Hugging Face 的 owner/repository")

    @field_validator("pip_packages")
    @classmethod
    def safe_pip_packages(cls, value: list[str]) -> list[str]:
        return _validate_pip_packages(value)

    @field_validator("source_repo")
    @classmethod
    def valid_source_repo(cls, value: str) -> str:
        if not value:
            return ""
        return _validate_github_or_slug(value)

    @model_validator(mode="after")
    def consistent_aux(self):
        if self.aux_repo and not self.aux_revision:
            raise ValueError("设置 aux_repo 时必须提供 40 位十六进制 aux_revision")
        if self.custom_voice_repo and not self.custom_voice_revision:
            raise ValueError(
                "设置 custom_voice_repo 时必须提供 40 位十六进制 custom_voice_revision"
            )
        if self.source_repo and not self.source_commit:
            raise ValueError("设置 source_repo 时必须提供 40 位十六进制 source_commit")
        seen_presets: set[str] = set()
        for preset in self.voice_presets:
            if preset.id in seen_presets:
                raise ValueError(f"内置音色 ID 重复：{preset.id}")
            seen_presets.add(preset.id)
        return self


class ComfyPipelineSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal[
        "comfy_standard",
        "digital_human",
        "fashion_tryon",
        "anime_drama",
        "short_drama",
        "audio_extract",
    ] = "comfy_standard"
    video_backend: Literal[
        "infinitetalk",
        "longcat_avatar",
        "longcat_avatar_native",
        "anime_wan_hybrid",
        "anime_ltx23",
        "minimax_h3_ref2va",
        "custom",
    ] = "custom"
    default_tts_engine: str = Field(
        default="voxcpm2", max_length=80, pattern=r"^(?:[a-zA-Z0-9_-]{1,80})?$"
    )
    supported_tts_engines: list[str] = Field(default_factory=list, max_length=16)
    max_segment_seconds: float = Field(default=45.0, ge=3.0, le=300.0)
    tail_frame_offset_seconds: float = Field(default=0.08, ge=0.0, le=1.0)
    output_fps: int = Field(default=25, ge=1, le=60)
    target_width: int = Field(default=1280, ge=64, le=4096)
    target_height: int = Field(default=720, ge=64, le=4096)
    upscale_mode: Literal[
        "none",
        "ai_2x",
        "anime_2x_sharp",
        "lanczos",
        "auto",
        "seedvr2_7b",
        "seedvr2_7b_sharp",
        "flashvsr_plus",
    ] = "none"
    audio_node_key: str = Field(default="", max_length=160)
    image_node_key: str = Field(default="", max_length=160)
    prompt_node_key: str = Field(default="", max_length=160)
    frames_node_key: str = Field(default="", max_length=160)
    width_node_key: str = Field(default="", max_length=160)
    height_node_key: str = Field(default="", max_length=160)
    fps_node_key: str = Field(default="", max_length=160)
    steps_node_key: str = Field(default="", max_length=160)
    seed_node_key: str = Field(default="", max_length=160)

    @field_validator("supported_tts_engines")
    @classmethod
    def valid_supported_tts_engines(cls, value: list[str]) -> list[str]:
        for engine_id in value:
            if not isinstance(engine_id, str) or not _WORKFLOW_ID_RE.fullmatch(engine_id):
                raise ValueError(f"非法的 TTS 引擎 ID: {engine_id!r}")
        return value

    @field_validator(
        "audio_node_key",
        "image_node_key",
        "prompt_node_key",
        "frames_node_key",
        "width_node_key",
        "height_node_key",
        "fps_node_key",
        "steps_node_key",
        "seed_node_key",
    )
    @classmethod
    def valid_node_key(cls, value: str) -> str:
        if not value:
            return ""
        _validate_field_key(value)
        return value

    @model_validator(mode="after")
    def consistent_pipeline(self):
        if (
            self.video_backend == "longcat_avatar_native"
            and self.kind != "digital_human"
        ):
            raise ValueError(
                "video_backend 为 longcat_avatar_native 时流水线类型必须为 digital_human"
            )
        return self


class WorkflowField(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    key: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=160)
    node_id: str = Field(min_length=1, max_length=80)
    input_name: str = Field(min_length=1, max_length=80)
    field_type: Literal[
        "text",
        "textarea",
        "number",
        "integer",
        "boolean",
        "select",
        "image",
        "audio",
    ]
    default: str | int | float | bool | None = None
    options: list[str] = Field(default_factory=list, max_length=128)
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    description: str = Field(default="", max_length=400)
    group: str = Field(default="", max_length=64)
    required: bool = False
    visible_when: dict[str, StrictStr | StrictBool] | None = None
    option_labels: dict[str, str] = Field(default_factory=dict, max_length=128)

    @field_validator("visible_when", mode="before")
    @classmethod
    def valid_visible_when(
        cls, value: Any
    ) -> dict[str, str | bool] | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("visible_when 必须为对象")
        if len(value) > 16:
            raise ValueError("visible_when 条件数量不能超过 16 个")
        for key, cond in value.items():
            _validate_field_key(key)
            if not isinstance(cond, (str, bool)):
                raise ValueError(f"visible_when 条件 {key} 的值必须为字符串或布尔值")
            if isinstance(cond, str) and len(cond) > 160:
                raise ValueError(f"visible_when 条件 {key} 的字符串值长度不能超过 160")
        return value

    @model_validator(mode="after")
    def consistent(self):
        expected_key = f"{self.node_id}.{self.input_name}"
        if self.key != expected_key:
            raise ValueError("字段 key 必须为 {node_id}.{input_name}")
        parsed_node_id, parsed_input_name = _validate_field_key(self.key)
        if parsed_node_id != self.node_id or parsed_input_name != self.input_name:
            raise ValueError(f"非法字段键: {self.key!r}")
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError("min_value 不能大于 max_value")
        if self.step is not None and self.step <= 0:
            raise ValueError("step 必须大于 0")
        if len(self.options) > 128:
            raise ValueError("选项数量不能超过 128 个")
        if len(self.option_labels) > 128:
            raise ValueError("选项标签数量不能超过 128 个")
        if self.default is not None:
            if self.field_type == "boolean":
                if not isinstance(self.default, bool):
                    raise ValueError(f"布尔字段 {self.key} 的默认值必须为布尔值")
            elif self.field_type == "integer":
                if isinstance(self.default, bool):
                    raise ValueError(f"整数字段 {self.key} 的默认值不能为布尔值")
                if isinstance(self.default, float):
                    if not math.isfinite(self.default) or not self.default.is_integer():
                        raise ValueError(f"整数字段 {self.key} 的默认值必须为整数")
                elif isinstance(self.default, str):
                    if not re.fullmatch(r"[+-]?\d+", self.default.strip()):
                        raise ValueError(f"整数字段 {self.key} 的默认值必须为整数")
                elif not isinstance(self.default, int):
                    raise ValueError(f"整数字段 {self.key} 的默认值必须为整数")
            elif self.field_type == "number":
                if isinstance(self.default, bool):
                    raise ValueError(f"数值字段 {self.key} 的默认值不能为布尔值")
                if isinstance(self.default, str):
                    try:
                        parsed_num = float(self.default.strip())
                    except ValueError:
                        raise ValueError(f"数值字段 {self.key} 的默认值必须为数字") from None
                    if not math.isfinite(parsed_num):
                        raise ValueError(f"数值字段 {self.key} 的默认值必须为有限数字")
                elif isinstance(self.default, (int, float)):
                    if not math.isfinite(float(self.default)):
                        raise ValueError(f"数值字段 {self.key} 的默认值必须为有限数字")
                else:
                    raise ValueError(f"数值字段 {self.key} 的默认值必须为数字")
        if (
            self.field_type == "select"
            and self.options
            and isinstance(self.default, str)
            and self.default != ""
            and self.default not in self.options
        ):
            raise ValueError(f"下拉字段 {self.key} 的默认值不在 options 列表中")
        return self


def _check_workflow_nesting_depth(
    value: Any, max_depth: int = MAX_WORKFLOW_NESTING_DEPTH
) -> None:
    """Iteratively cap JSON container nesting depth before serialization/deepcopy."""
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        if isinstance(current, dict):
            children = current.values()
        elif isinstance(current, (list, tuple)):
            children = current
        else:
            continue
        if depth > max_depth:
            raise ValueError(f"工作流 JSON 嵌套层级超过 {max_depth} 层上限")
        next_depth = depth + 1
        for child in children:
            if isinstance(child, (dict, list, tuple)):
                if next_depth > max_depth:
                    raise ValueError(f"工作流 JSON 嵌套层级超过 {max_depth} 层上限")
                stack.append((child, next_depth))


def validate_comfy_api_workflow(workflow: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(workflow, dict):
        raise ValueError("工作流必须为 JSON 对象")
    if not workflow:
        raise ValueError("工作流不能为空")
    if (
        "nodes" in workflow
        and isinstance(workflow["nodes"], list)
        and ("links" in workflow or "version" in workflow)
    ):
        raise ValueError(
            "检测到这是 ComfyUI 画布保存格式，请在 ComfyUI 中开启 Dev Mode 并使用「Save (API Format)」导出后再导入"
        )
    if len(workflow) > _MAX_WORKFLOW_NODES:
        raise ValueError(f"工作流节点数量不能超过 {_MAX_WORKFLOW_NODES} 个")
    _check_workflow_nesting_depth(workflow, MAX_WORKFLOW_NESTING_DEPTH)
    try:
        encoded = json.dumps(
            workflow, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("工作流包含无法序列化的内容") from exc
    if len(encoded) > MAX_WORKFLOW_BYTES:
        raise ValueError(
            f"工作流体积超过限制（最大 {MAX_WORKFLOW_BYTES // (1024 * 1024)} MiB）"
        )

    normalized: dict[str, dict[str, Any]] = {}
    for node_id, node in workflow.items():
        if not isinstance(node_id, str) or not _NODE_ID_RE.fullmatch(node_id):
            raise ValueError(f"非法节点 ID: {node_id!r}")
        if not isinstance(node, dict):
            raise ValueError(f"节点 {node_id} 必须为对象")
        class_type = node.get("class_type")
        if (
            not isinstance(class_type, str)
            or not class_type.strip()
            or len(class_type.strip()) > 160
        ):
            raise ValueError(f"节点 {node_id} 缺少有效的 class_type")
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            raise ValueError(f"节点 {node_id} 缺少有效的 inputs 对象")
        if any(not isinstance(k, str) or not k for k in inputs):
            raise ValueError(f"节点 {node_id} 包含非法输入名称")
        node_copy = copy.deepcopy(node)
        node_copy["class_type"] = class_type.strip()
        normalized[node_id] = node_copy
    return normalized


_NUMERIC_SPECS: dict[
    str,
    tuple[
        Literal["integer", "number"],
        str,
        int,
        float | None,
        float | None,
        float | None,
    ],
] = {
    "width": ("integer", "宽度", 10, 64, 4096, 8),
    "height": ("integer", "高度", 11, 64, 4096, 8),
    "length": ("integer", "帧数", 12, 1, None, None),
    "frame_count": ("integer", "帧数", 12, 1, None, None),
    "fps": ("number", "帧率 (FPS)", 13, 1, 60, None),
    "batch_size": ("integer", "批次大小", 14, 1, None, None),
    "steps": ("integer", "采样步数", 20, 1, 200, None),
    "cfg": ("number", "CFG 引导系数", 21, 0, 30, 0.1),
    "denoise": ("number", "重绘幅度", 22, 0, 1, 0.05),
    "seed": ("integer", "随机种子", 23, 0, None, None),
    "noise_seed": ("integer", "随机种子", 23, 0, None, None),
}

_TEXT_INPUT_NAMES = {
    "text",
    "prompt",
    "positive",
    "negative",
    "string",
    "positive_prompt",
    "negative_prompt",
}

_NON_PROMPT_STRING_INPUT_NAMES = {
    "model_name",
    "precision",
    "quantization",
    "device",
    "load_device",
    "base_precision",
    "attention_mode",
}

_IMAGE_LOADER_INPUT_NAMES = {"image", "image_path", "file", "filename"}
_AUDIO_LOADER_INPUT_NAMES = {"audio", "audio_file", "audio_path", "file", "filename"}


def _prompt_label_and_priority(
    title: str, class_type_lower: str, input_name_lower: str
) -> tuple[str, int]:
    title_lower = title.lower()
    if (
        "negative" in title_lower
        or "反向" in title
        or "负向" in title
        or "negative" in input_name_lower
    ):
        return _trim_label(f"{title} · 反向提示词"), 4
    if (
        "positive" in title_lower
        or "正向" in title
        or "positive" in input_name_lower
        or "prompt" in title_lower
        or "prompt" in input_name_lower
        or "encode" in class_type_lower
    ):
        return _trim_label(f"{title} · 正向提示词"), 2
    return _trim_label(f"{title} · 文本输入"), 3


def extract_workflow_fields(workflow: dict[str, Any]) -> list[WorkflowField]:
    if not isinstance(workflow, dict):
        return []
    extracted: list[WorkflowField] = []
    for node_id in sorted(
        (k for k in workflow if isinstance(k, str)), key=_node_sort_key
    ):
        if node_id != "pipeline" and not _NODE_ID_RE.fullmatch(node_id):
            continue
        node = workflow.get(node_id)
        if not isinstance(node, dict):
            continue
        class_type = node.get("class_type")
        inputs = node.get("inputs")
        if (
            not isinstance(class_type, str)
            or not class_type.strip()
            or not isinstance(inputs, dict)
        ):
            continue
        class_type = class_type.strip()
        ct_lower = class_type.lower()
        title = _node_title(node, class_type)

        node_fields: list[tuple[int, str, WorkflowField]] = []
        for input_name, val in inputs.items():
            if not isinstance(input_name, str) or not input_name:
                continue
            if len(node_id) > 80 or len(input_name) > 80:
                continue
            key = f"{node_id}.{input_name}"
            if len(key) > 160 or _is_node_link(val):
                continue

            name_lower = input_name.lower()

            if isinstance(val, str) and (
                (
                    "loadimage" in ct_lower
                    and name_lower != "upload"
                    and (name_lower in _IMAGE_LOADER_INPUT_NAMES or "image" in name_lower)
                )
                or (name_lower == "image" and "load" in ct_lower)
            ):
                node_fields.append(
                    (
                        0,
                        input_name,
                        WorkflowField(
                            key=key,
                            label=_trim_label(f"{title} · 参考图片"),
                            node_id=node_id,
                            input_name=input_name,
                            field_type="image",
                            default=val,
                        ),
                    )
                )
                continue

            if isinstance(val, str) and (
                (
                    "loadaudio" in ct_lower
                    and name_lower not in ("upload", "audioui")
                    and (name_lower in _AUDIO_LOADER_INPUT_NAMES or "audio" in name_lower)
                )
                or (name_lower == "audio" and "load" in ct_lower)
            ):
                node_fields.append(
                    (
                        1,
                        input_name,
                        WorkflowField(
                            key=key,
                            label=_trim_label(f"{title} · 输入音频"),
                            node_id=node_id,
                            input_name=input_name,
                            field_type="audio",
                            default=val,
                        ),
                    )
                )
                continue

            if (
                isinstance(val, str)
                and name_lower not in _NON_PROMPT_STRING_INPUT_NAMES
                and (
                    any(tok in ct_lower for tok in ("text", "prompt", "string"))
                    or name_lower in _TEXT_INPUT_NAMES
                )
            ):
                label, priority = _prompt_label_and_priority(title, ct_lower, name_lower)
                node_fields.append(
                    (
                        priority,
                        input_name,
                        WorkflowField(
                            key=key,
                            label=label,
                            node_id=node_id,
                            input_name=input_name,
                            field_type="textarea",
                            default=val,
                        ),
                    )
                )
                continue

            if (
                name_lower in _NUMERIC_SPECS
                and isinstance(val, (int, float))
                and not isinstance(val, bool)
                and math.isfinite(float(val))
            ):
                field_type, cn_name, priority, min_v, max_v, step_v = _NUMERIC_SPECS[
                    name_lower
                ]
                default_val: int | float = (
                    int(val) if field_type == "integer" else float(val)
                )
                node_fields.append(
                    (
                        priority,
                        input_name,
                        WorkflowField(
                            key=key,
                            label=_trim_label(f"{title} · {cn_name}"),
                            node_id=node_id,
                            input_name=input_name,
                            field_type=field_type,
                            default=default_val,
                            min_value=min_v,
                            max_value=max_v,
                            step=step_v,
                        ),
                    )
                )

        node_fields.sort(key=lambda item: (item[0], item[1]))
        for _, _, field in node_fields:
            extracted.append(field)
            if len(extracted) >= _MAX_AUTO_FIELDS:
                return extracted
    return extracted


def apply_workflow_overrides(
    workflow: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    media_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    result = copy.deepcopy(workflow)

    def _target_inputs(key: str) -> tuple[dict[str, Any], str] | None:
        if not isinstance(key, str) or "." not in key:
            return None
        node_id, input_name = key.split(".", 1)
        node = result.get(node_id)
        if not isinstance(node, dict):
            return None
        inputs = node.get("inputs")
        if not isinstance(inputs, dict) or input_name not in inputs:
            return None
        if _is_node_link(inputs[input_name]):
            return None
        return inputs, input_name

    if overrides:
        for key, value in overrides.items():
            target = _target_inputs(key)
            if target is None:
                continue
            inputs, input_name = target
            if isinstance(value, bool):
                existing = inputs[input_name]
                if not isinstance(existing, bool):
                    raise ValueError(f"字段 {key} 不接受布尔值覆盖")
                inputs[input_name] = value
            elif isinstance(value, int):
                inputs[input_name] = value
            elif isinstance(value, float):
                if not math.isfinite(value):
                    raise ValueError(f"字段 {key} 包含非法浮点值")
                existing = inputs[input_name]
                if (
                    isinstance(existing, int)
                    and not isinstance(existing, bool)
                    and value.is_integer()
                ):
                    inputs[input_name] = int(value)
                else:
                    inputs[input_name] = value
            elif isinstance(value, str):
                inputs[input_name] = value

    if media_map:
        for key, filename in media_map.items():
            if not isinstance(filename, str) or not filename:
                continue
            target = _target_inputs(key)
            if target is None:
                continue
            inputs, input_name = target
            inputs[input_name] = filename

    return result


class WorkflowTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    source: Literal["builtin", "custom"] = "custom"
    min_vram_mib: int = Field(default=0, ge=0)
    min_disk_mib: int = Field(default=0, ge=0)
    recommended_gpu: str = Field(default="", max_length=120)
    license: str = Field(default="", max_length=160)
    commercial_ok: bool = True
    license_notice: str = Field(default="", max_length=600)
    created_at: float = Field(default=0.0, ge=0)
    updated_at: float = Field(default=0.0, ge=0)
    custom_nodes: list[ComfyNodeSpec] = Field(default_factory=list, max_length=32)
    node_patches: list[ComfyNodePatch] = Field(default_factory=list, max_length=16)
    pip_packages: list[str] = Field(default_factory=list, max_length=64)
    models: list[ComfyModelRef] = Field(default_factory=list, max_length=32)
    pipeline: ComfyPipelineSpec | None = None
    workflow: dict[str, Any]
    fields: list[WorkflowField] = Field(default_factory=list, max_length=64)
    node_count: int = Field(default=0, ge=0)

    @field_validator("name")
    @classmethod
    def non_blank_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("工作流名称不能为空")
        return name

    @field_validator("pip_packages")
    @classmethod
    def safe_pip_packages(cls, value: list[str]) -> list[str]:
        return _validate_pip_packages(value)

    @field_validator("workflow")
    @classmethod
    def valid_workflow(cls, value: Any) -> dict[str, dict[str, Any]]:
        return validate_comfy_api_workflow(value)

    @model_validator(mode="after")
    def populate_defaults(self):
        if self.source != "builtin" and (
            self.custom_nodes
            or self.pip_packages
            or self.node_patches
            or self.models
            or self.pipeline is not None
        ):
            raise ValueError(
                "自定义工作流模板不允许声明远端依赖包、模型下载或流水线配置"
            )
        if self.node_patches:
            custom_node_names = {node.name for node in self.custom_nodes}
            for patch in self.node_patches:
                if patch.node_name not in custom_node_names:
                    raise ValueError(
                        f"节点补丁引用了未在 custom_nodes 中声明的节点: {patch.node_name!r}"
                    )
        self.node_count = len(self.workflow)
        if not self.fields:
            self.fields = extract_workflow_fields(self.workflow)
        field_keys = {field.key for field in self.fields}
        for field in self.fields:
            if field.visible_when:
                for ref_key in field.visible_when:
                    if ref_key not in field_keys:
                        raise ValueError(
                            f"字段 {field.key} 的 visible_when 引用了未声明的字段: {ref_key!r}"
                        )
        return self


class WorkflowImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default="", pattern=r"^(?:[a-zA-Z0-9_-]{1,80})?$")
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    workflow: dict[str, Any]

    @field_validator("name")
    @classmethod
    def non_blank_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("工作流名称不能为空")
        return name

    @field_validator("workflow")
    @classmethod
    def valid_workflow(cls, value: Any) -> dict[str, dict[str, Any]]:
        return validate_comfy_api_workflow(value)


def validate_colabone_hf_token(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("hf_token 必须为字符串")
    if len(value) > 512:
        raise ValueError("hf_token 长度不能超过 512")
    if any(
        ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F
        for c in value
    ):
        raise ValueError("hf_token 包含非法空白或控制字符")
    token = value.strip(" ")
    if any(c.isspace() for c in token):
        raise ValueError("hf_token 包含非法空白或控制字符")
    if len(token) > 512:
        raise ValueError("hf_token 长度不能超过 512")
    return token


_validate_hf_token = validate_colabone_hf_token


class WorkflowRunRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )
    workflow_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    overrides: dict[str, str | int | float | bool] = Field(default_factory=dict)
    inputs: dict[str, str] = Field(default_factory=dict)
    hf_token: str = Field(default="", max_length=512, repr=False)
    minimax_api_key: str = Field(default="", max_length=512, pattern=r"^[!-~]*$", repr=False, exclude=True)
    minimax_region: Literal["", "cn", "global"] = Field(default="", exclude=True)
    auto_release_after_sync: StrictBool = False
    skip_auto_release: StrictBool = False

    @model_validator(mode="after")
    def check_regeneration_credentials(self) -> WorkflowRunRequest:
        if self.minimax_api_key or self.minimax_region:
            if self.workflow_id != "short-drama-h3" or self.skip_auto_release:
                raise ValueError("仅机主可在短剧片场使用 MiniMax 再生成")
            colabone_short_drama_request(self)
        return self

    @field_validator("hf_token")
    @classmethod
    def valid_hf_token(cls, value: str) -> str:
        return validate_colabone_hf_token(value)

    @field_validator("overrides")
    @classmethod
    def valid_overrides(
        cls, value: dict[str, str | int | float | bool]
    ) -> dict[str, str | int | float | bool]:
        if len(value) > 128:
            raise ValueError("参数覆盖项数量不能超过 128 个")
        for key, item in value.items():
            _validate_field_key(key)
            if isinstance(item, str) and len(item) > MAX_OVERRIDE_STRING_LENGTH:
                raise ValueError(
                    f"字段 {key} 的文本长度不能超过 {MAX_OVERRIDE_STRING_LENGTH} 个字符"
                )
        return value

    @field_validator("inputs")
    @classmethod
    def valid_inputs(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 32:
            raise ValueError("输入素材数量不能超过 32 个")
        for key, asset_id in value.items():
            _validate_field_key(key)
            if not isinstance(asset_id, str) or not _ASSET_ID_RE.fullmatch(asset_id):
                raise ValueError(f"非法素材 ID: {asset_id!r}")
        return value


class ColabOneWorkflowAutoReleaseRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )
    enabled: StrictBool


class ComfyTtsPreviewRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )
    engine_id: str = Field(
        min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]{1,80}$"
    )
    voice_preset: str = Field(
        default="", max_length=64, pattern=r"^(?:[a-zA-Z0-9_-]{1,64})?$"
    )
    preview_text: str = Field(default="", max_length=600)
    voice_prompt: str = Field(default="", max_length=600)
    emotion_prompt: str = Field(default="", max_length=240)
    ref_audio_input_id: str = Field(
        default="", max_length=64, pattern=r"^(?:[a-f0-9]{32})?$"
    )
    ref_text: str = Field(default="", max_length=600)
    emotion_ref_input_id: str = Field(
        default="", max_length=64, pattern=r"^(?:[a-f0-9]{32})?$"
    )
    hf_token: str = Field(default="", max_length=512, repr=False)

    @field_validator("hf_token")
    @classmethod
    def valid_hf_token(cls, value: str) -> str:
        return validate_colabone_hf_token(value)


class ComfyTtsPreviewPrefetchItem(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )
    voice_preset: str = Field(
        min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]{1,64}$"
    )
    preview_text: str = Field(default="", max_length=600)
    voice_prompt: str = Field(default="", max_length=600)
    emotion_prompt: str = Field(default="", max_length=240)


class ComfyTtsPreviewPrefetchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )
    engine_id: str = Field(
        min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]{1,80}$"
    )
    items: list[ComfyTtsPreviewPrefetchItem] = Field(min_length=1, max_length=24)
    hf_token: str = Field(default="", max_length=512, repr=False)

    @field_validator("hf_token")
    @classmethod
    def valid_hf_token(cls, value: str) -> str:
        return validate_colabone_hf_token(value)


class WorkflowOutputRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    workflow_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    workflow_name: str = Field(min_length=1, max_length=160)
    kind: Literal["image", "video", "audio", "subtitle"]
    filename: str = Field(min_length=1, max_length=255)
    extension: Literal[
        "png", "jpg", "jpeg", "webp", "gif", "mp4", "webm", "wav", "mp3", "flac", "srt", "ass"
    ]
    mime: str = Field(min_length=1, max_length=100)
    size: int = Field(gt=0, le=MAX_OUTPUT_BYTES)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    created_at: float = Field(ge=0)
    elapsed: float = Field(default=0.0, ge=0)
    prompt_id: str = Field(default="", max_length=120)
    task_id: str = Field(default="", max_length=120)
    drive_exported: bool = False
    drive_path: str = Field(default="", max_length=600)
    drive_folder: str = Field(default="", max_length=300)
    drive_file_id: str = Field(default="", max_length=256)
    drive_web_view_link: str = Field(default="", max_length=600)
    drive_mode: str = Field(default="", max_length=40)
    hand_audit: dict[str, Any] | None = None
    run_config: dict[str, Any] | None = None

    @field_validator("hand_audit")
    @classmethod
    def valid_hand_audit(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("hand_audit 必须是字典")
        import json as _json

        try:
            raw = _json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("hand_audit 元数据格式不合法") from exc
        if len(raw.encode("utf-8")) > 16384:
            raise ValueError("hand_audit 元数据超过大小上限")
        return value

    @field_validator("run_config")
    @classmethod
    def valid_run_config(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("run_config 必须是字典")
        import json as _json

        try:
            raw = _json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("run_config 元数据格式不合法") from exc
        if len(raw.encode("utf-8")) > 65536:
            raise ValueError("run_config 元数据超过大小上限")
        return value

    @field_validator("filename")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        if (
            value in (".", "..")
            or ".." in value
            or "/" in value
            or "\\" in value
            or "\x00" in value
        ):
            raise ValueError("输出文件名不合法")
        return value

    @model_validator(mode="after")
    def consistent(self):
        expected = ALLOWED_OUTPUT_MIME.get(self.extension)
        if expected != (self.kind, self.mime):
            raise ValueError("输出文件格式与类型不匹配")
        return self


class ComfyCanvasConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    mode: Literal["named"] = "named"
    domain: str = Field(default="", max_length=300)
    tunnel_token: str = Field(default="", max_length=8000, repr=False)

    @model_validator(mode="after")
    def valid(self):
        self.domain = _normalize_domain(self.domain)
        self.tunnel_token = _extract_tunnel_token(self.tunnel_token)
        return self


class ComfyCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repo: str
    tag: str = Field(min_length=1, max_length=120)
    commit: str = Field(pattern=r"^[a-fA-F0-9]{40}$")
    port: int = Field(default=8188, ge=1024, le=65535)
    proxy_port: int = Field(default=8189, ge=1024, le=65535)
    templates: list[WorkflowTemplate] = Field(default_factory=list)
    tts_engines: list[ComfyTtsEngineSpec] = Field(default_factory=list)

    @field_validator("repo")
    @classmethod
    def valid_repo(cls, value: str) -> str:
        return _validate_github_or_slug(value)

    @model_validator(mode="after")
    def valid_catalog(self):
        if self.port == self.proxy_port:
            raise ValueError("ComfyUI 端口与代理端口不能相同")
        if len({t.id for t in self.templates}) != len(self.templates):
            raise ValueError("内置工作流模板 ID 重复")
        engine_ids = {e.id for e in self.tts_engines}
        if len(engine_ids) != len(self.tts_engines):
            raise ValueError("内置 TTS 引擎 ID 重复")
        if engine_ids:
            for tmpl in self.templates:
                pipeline = tmpl.pipeline
                if pipeline is None:
                    continue
                if (
                    pipeline.default_tts_engine
                    and pipeline.default_tts_engine not in engine_ids
                ):
                    raise ValueError(
                        f"模板 {tmpl.id!r} 的默认 TTS 引擎未在 tts_engines 中声明: {pipeline.default_tts_engine!r}"
                    )
                for engine_id in pipeline.supported_tts_engines:
                    if engine_id not in engine_ids:
                        raise ValueError(
                            f"模板 {tmpl.id!r} 引用了未在 tts_engines 中声明的 TTS 引擎: {engine_id!r}"
                        )
        return self


class ColabOneAnimeDialogueLine(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    speaker_id: str = Field(default="", max_length=80)
    speaker_name: str = Field(default="", max_length=120)
    text_primary: str = Field(default="", max_length=1200)
    text_secondary: str = Field(default="", max_length=1200)
    language: Literal["zh", "ja", "en"] = "zh"
    tts_engine: str = Field(default="", max_length=80)
    voice_preset: str = Field(default="", max_length=64)
    voice_prompt: str = Field(default="", max_length=600)
    voice_ref_audio: str = Field(default="", max_length=256)
    voice_ref_text: str = Field(default="", max_length=600)
    emotion_prompt: str = Field(default="", max_length=240)
    emotion_ref_audio: str = Field(default="", max_length=256)
    speaker_box: list[float] | None = Field(default=None, min_length=4, max_length=4)


class ColabOneAnimeShotSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    shot_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    scene_id: str = Field(default="scene_1", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    title: str = Field(default="", max_length=160)
    shot_type: Literal[
        "talking_single",
        "talking_dual",
        "action_i2v",
        "action_flf2v",
        "parallax_25d",
        "establishing",
    ] = "action_i2v"
    video_engine_override: Literal[
        "", "auto", "anisora_v32", "wan22_i2v", "wan22_s2v", "infinitetalk", "ltx23", "parallax_25d"
    ] = ""
    cast_ids: list[str] = Field(default_factory=list, max_length=8)
    cast_images: list[str] = Field(default_factory=list, max_length=12)
    scene_image: str = Field(default="", max_length=256)
    start_keyframe: str = Field(default="", max_length=256)
    end_keyframe: str = Field(default="", max_length=256)
    visual_prompt: str = Field(default="", max_length=4000)
    end_frame_prompt: str = Field(default="", max_length=2000)
    negative_prompt: str = Field(default="", max_length=2000)
    camera_motion: str = Field(default="auto", max_length=120)
    duration_seconds: float = Field(default=4.0, ge=1.5, le=20.0)
    dialogues: list[ColabOneAnimeDialogueLine] = Field(default_factory=list, max_length=4)
    sfx_prompt: str = Field(default="", max_length=600)
    anime_sfx_tags: list[str] = Field(default_factory=list, max_length=8)
    custom_sfx_audio: str = Field(default="", max_length=256)
    transition_out: Literal["cut", "crossfade", "flash_white", "fade_black"] = "cut"
    seed: int = Field(default=42, ge=0, le=2147483647)


class ColabOneAnimeSceneSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    scene_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    title: str = Field(default="", max_length=160)
    location_image: str = Field(default="", max_length=256)
    bgm_mode: Literal["ace_step_1_5", "custom_audio", "none"] = "ace_step_1_5"
    bgm_prompt: str = Field(default="", max_length=800)
    bgm_bpm: int = Field(default=100, ge=40, le=220)
    bgm_audio: str = Field(default="", max_length=256)
    bgm_seed: int = Field(default=1024, ge=0, le=2147483647)


class ColabOneAnimeEpisodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    project_id: str = Field(default="quick_episode", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    title: str = Field(default="", max_length=160)
    anime_style: Literal["jp_cel", "cn_cinematic"] = "jp_cel"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    target_fps: int = Field(default=24, ge=12, le=30)
    keyframe_engine: Literal["qwen21", "minimax_h3", "colab_flux2"] = "qwen21"
    video_engine: Literal[
        "wan_hybrid", "anisora_v32", "wan22_s2v", "infinitetalk", "ltx23", "parallax_25d"
    ] = "wan_hybrid"
    precision_mode: Literal["auto", "bf16_hybrid", "fp8_fast"] = "auto"
    sfx_engine: Literal["auto", "hunyuan_foley", "mmaudio_v2", "off"] = "auto"
    upscale_mode: Literal["anime_2x_sharp", "flashvsr_plus", "none"] = "anime_2x_sharp"
    deflicker_enabled: bool = True
    subtitle_mode: Literal["bilingual_zh_ja", "zh", "ja", "none"] = "bilingual_zh_ja"
    subtitle_burn_in: bool = True
    export_stems_pack: bool = True
    scenes: list[ColabOneAnimeSceneSpec] = Field(default_factory=list, max_length=32)
    shots: list[ColabOneAnimeShotSpec] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def _validate_unique_ids(self) -> ColabOneAnimeEpisodeSpec:
        seen_shots: set[str] = set()
        for sh in self.shots:
            if sh.shot_id in seen_shots:
                raise ValueError(f"分镜编号重复：{sh.shot_id!r}")
            seen_shots.add(sh.shot_id)
        seen_scenes: set[str] = set()
        for sc in self.scenes:
            if sc.scene_id in seen_scenes:
                raise ValueError(f"场次编号重复：{sc.scene_id!r}")
            seen_scenes.add(sc.scene_id)
        return self


# Only the H3 speech prompt may use these sound-alikes. If no familiar
# unambiguous character exists, retain the original and direct the reading.
COLABONE_DRAMA_READINGS = {
    "行": {"xing2": "形", "hang2": "航"},
    "重": {"zhong4": "众", "chong2": "崇"},
    "长": {"chang2": "常", "zhang3": "掌"},
    "还": {"hai2": "孩", "huan2": "环"},
    "得": {"de2": "德", "dei3": "得"},
    "着": {"zhao2": "着", "zhuo2": "卓"},
    "乐": {"yue4": "月", "le4": "乐"},
    "藏": {"cang2": "藏", "zang4": "葬"},
    "觉": {"jue2": "决", "jiao4": "叫"},
    "便": {"bian4": "变", "pian2": "骈"},
    "朝": {"chao2": "潮", "zhao1": "招"},
    "差": {"cha1": "插", "cha4": "岔", "chai1": "钗"},
    "薄": {"bao2": "雹", "bo2": "博"},
    "传": {"chuan2": "船", "zhuan4": "传"},
    "解": {"jie3": "姐", "xie4": "谢"},
    "弹": {"dan4": "但", "tan2": "谈"},
    "数": {"shu3": "暑", "shu4": "树"},
    "角": {"jiao3": "脚", "jue2": "决"},
}


class ColabOneDramaReading(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    index: int = Field(ge=0, lt=1200)
    char: str = Field(min_length=1, max_length=1)
    pinyin: str = Field(pattern=r"^[a-z]{1,6}[1-4]$")


class ColabOneShortDramaLine(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    speaker_name: str = Field(min_length=1, max_length=120)
    text_primary: str = Field(min_length=1, max_length=1200)
    language: Literal["zh", "ja", "en"] = "zh"
    emotion_prompt: str = Field(default="", max_length=240)
    delivery: Literal["dialogue", "narration", "inner"] = "dialogue"
    readings: list[ColabOneDramaReading] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def matching_readings(self) -> ColabOneShortDramaLine:
        seen: set[int] = set()
        for hint in self.readings:
            if self.language != "zh" or hint.pinyin not in COLABONE_DRAMA_READINGS.get(hint.char, {}):
                raise ValueError("请选择支持的中文多音字读音")
            if hint.index in seen or self.text_primary[hint.index:hint.index + 1] != hint.char:
                raise ValueError("读音位置重复或与台词不符，请重新标注")
            seen.add(hint.index)
        return self

    @model_validator(mode="before")
    @classmethod
    def narrator_voice(cls, data: Any) -> Any:
        # Narration has one external voice and never borrows a cast identity.
        if isinstance(data, dict) and data.get("delivery") == "narration":
            return {**data, "speaker_name": "Narrator"}
        return data


class ColabOneShortDramaShot(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)
    shot_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    kind: Literal["shot", "reaction", "cutaway", "card"] = "shot"
    scene: str = Field(default="", max_length=300)
    take: int = Field(default=1, ge=1, le=999)
    seed: int = Field(ge=0, le=2147483647)
    duration_seconds: int = Field(ge=1, le=15)
    visual_prompt: str = Field(min_length=1, max_length=4000)
    framing: str = Field(default="", max_length=160)
    camera_motion: str = Field(default="", max_length=240)
    continuity: str = Field(default="", max_length=600)
    sfx_prompt: str = Field(default="", max_length=600)
    start_keyframe: str = Field(default="", max_length=128)
    continue_previous: StrictBool = False
    end_keyframe: str = Field(default="", max_length=128)
    scene_image: str = Field(default="", max_length=128)
    offscreen: bool = False
    cast_images: list[str] = Field(default_factory=list, max_length=9)
    cast_image_names: list[str] = Field(default_factory=list, max_length=9)
    cast_image_views: list[str] = Field(default_factory=list, max_length=9)
    # Each sheet carries 36 silent frames, independent of the nine picture slots.
    motion_sheets: list[str] = Field(default_factory=list, max_length=10)
    line_cue: Literal["", "start", "after"] = ""
    dialogues: list[ColabOneShortDramaLine] = Field(default_factory=list, max_length=8)

    def native_frames(self) -> int:
        frames = self.duration_seconds * 24
        return frames + (5 - frames) % 17

    def media(self) -> list[str]:
        # Uploaded pictures only. The runner prepends the local continuity
        # frame at sampling time, never taking its path or ID from a client.
        return [v for v in (self.start_keyframe, self.end_keyframe, self.scene_image, *self.cast_images) if v]

    @property
    def has_first_frame(self) -> bool:
        return bool(self.start_keyframe) or self.continue_previous

    @model_validator(mode="after")
    def check_references(self) -> ColabOneShortDramaShot:
        if self.motion_sheets:
            if self.kind == "card" or not 2 <= self.duration_seconds <= 14:
                raise ValueError("运动参考只支持 2 至 14 秒的非字幕镜头")
            if len(self.motion_sheets) != (self.native_frames() + 35) // 36 or any(
                not ref or len(ref) > 128 for ref in self.motion_sheets
            ):
                raise ValueError("运动参考与本镜帧数不符，请重新同步")
        count = len(self.media())
        if self.continue_previous:
            if self.start_keyframe:
                raise ValueError("接续上镜时不能同时指定首帧")
            if self.kind not in ("shot", "reaction") or self.offscreen or not self.cast_images:
                raise ValueError("仅有出镜人物参考图的实拍镜头能接续上镜")
            if count >= 9:
                raise ValueError("接续上镜需要预留一张首帧位置，其他参考图最多 8 张")
        if count > 9 or any(not ref.strip() for ref in self.cast_images):
            raise ValueError("每个镜头最多使用 9 张有效参考图")
        if self.offscreen and self.cast_images:
            raise ValueError("角色不出镜时请移除角色参考图")
        if self.line_cue and not self.dialogues:
            raise ValueError("有台词的镜头才能指定起声时机")
        if self.kind == "card" and (not self.start_keyframe or count != 1 or self.dialogues):
            raise ValueError("字幕卡需要单张画面且不能包含人物对白")
        if len(self.cast_image_names) != len(self.cast_images) or any(
            not name.strip() or len(name) > 120 for name in self.cast_image_names
        ):
            raise ValueError("角色名与参考图必须逐张对应")
        if self.cast_image_views and (
            len(self.cast_image_views) != len(self.cast_images)
            or any(not re.fullmatch(r"[A-Za-z0-9 .,()-]{0,80}", view) for view in self.cast_image_views)
        ):
            raise ValueError("定妆角度须与角色照片逐张对应，每张最多 80 个英文字符")
        return self


class ColabOneDramaMusicCue(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)
    # One-based cuts let short retakes reuse the music design without absolute timestamps.
    start: int = Field(strict=True, ge=1, le=64)
    mood: Literal["tender", "suspense", "action", "relief", "playful", "somber", "wonder", "neutral", "silence"]
    intensity: int = Field(strict=True, ge=1, le=5)
    brief: str = Field(default="", max_length=200)


class ColabOneDramaScore(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    mode: Literal["auto", "off"]
    cues: list[ColabOneDramaMusicCue] = Field(default_factory=list, max_length=64)
    remix_only: StrictBool = False

    @model_validator(mode="after")
    def check_cues(self) -> ColabOneDramaScore:
        if self.mode == "off":
            if self.cues:
                raise ValueError("仅原声模式不应携带配乐段落")
            return self
        if not self.cues or self.cues[0].start != 1 or any(
            a.start >= b.start for a, b in zip(self.cues, self.cues[1:])
        ):
            raise ValueError("自动配乐需从第 1 镜开始，后续段落须按镜头顺序排列")
        if all(c.mood == "silence" for c in self.cues):
            raise ValueError("请为至少一个段落选择配乐，或改用仅原声")
        return self


class ColabOneDramaSubtitleStyle(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, hide_input_in_errors=True)
    preset: Literal["cinema", "vertical_viral", "karaoke_pop", "capsule", "custom"] = "cinema"
    font_id: Literal[
        "noto_sans_cjk", "noto_serif_cjk", "smiley_sans", "lxgw_wenkai", "zcool_kuaile", "custom"
    ] = "noto_sans_cjk"
    custom_font: str = Field(default="", max_length=128)
    custom_font_name: str = Field(default="", max_length=120)
    font_size: int = Field(default=54, ge=20, le=140)
    bold: StrictBool = True
    italic: StrictBool = False
    letter_spacing: float = Field(default=1.0, ge=-4.0, le=20.0)
    primary_color: str = Field(default="#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    highlight_color: str = Field(default="#FFE047", pattern=r"^#[0-9A-Fa-f]{6}$")
    outline_color: str = Field(default="#111318", pattern=r"^#[0-9A-Fa-f]{6}$")
    outline_width: float = Field(default=3.0, ge=0.0, le=12.0)
    shadow_depth: float = Field(default=1.5, ge=0.0, le=10.0)
    bg_enabled: StrictBool = False
    bg_color: str = Field(default="#0B0D14", pattern=r"^#[0-9A-Fa-f]{6}$")
    bg_opacity: float = Field(default=0.68, ge=0.0, le=1.0)
    margin_v_pct: float = Field(default=14.0, ge=2.0, le=45.0)
    max_chars_per_line: int = Field(default=14, ge=4, le=48)
    highlight_mode: Literal["none", "karaoke_fill", "karaoke_pop", "keyword"] = "none"

    @model_validator(mode="after")
    def check_font(self) -> ColabOneDramaSubtitleStyle:
        if self.font_id == "custom" and not self.custom_font:
            raise ValueError("选择自定义字体时请先上传 TTF 或 OTF 字体文件")
        if self.font_id != "custom" and self.custom_font:
            raise ValueError("内置字体模式不应携带自定义字体文件引用")
        return self


class ColabOneDramaSubtitleWord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, hide_input_in_errors=True)
    text: str = Field(min_length=1, max_length=80)
    start_ms: int = Field(strict=True, ge=0, le=3_600_000)
    end_ms: int = Field(strict=True, ge=0, le=3_600_000)
    emphasis: StrictBool = False

    @model_validator(mode="after")
    def check_span(self) -> ColabOneDramaSubtitleWord:
        if self.end_ms < self.start_ms:
            raise ValueError("字幕词语结束时间不能早于开始时间")
        return self


class ColabOneDramaSubtitleCue(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, hide_input_in_errors=True)
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    shot_id: str = Field(default="", max_length=64)
    speaker: str = Field(default="", max_length=120)
    text: str = Field(min_length=1, max_length=600)
    start_ms: int = Field(strict=True, ge=0, le=3_600_000)
    end_ms: int = Field(strict=True, ge=1, le=3_600_000)
    language: Literal["zh", "en", "ja"] = "zh"
    words: list[ColabOneDramaSubtitleWord] = Field(default_factory=list, max_length=256)

    @model_validator(mode="after")
    def check_span(self) -> ColabOneDramaSubtitleCue:
        if self.end_ms <= self.start_ms:
            raise ValueError("单句字幕结束时间必须晚于开始时间")
        return self


class ColabOneDramaSubtitles(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, hide_input_in_errors=True)
    mode: Literal["auto", "off"] = "auto"
    burn_in_draft: StrictBool = False
    burn_in_final: StrictBool = True
    export_clean_master: StrictBool = True
    repackage_only: StrictBool = False
    style: ColabOneDramaSubtitleStyle = Field(default_factory=ColabOneDramaSubtitleStyle)
    cues: list[ColabOneDramaSubtitleCue] = Field(default_factory=list, max_length=1024)


class ColabOneShortDramaSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)
    project_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    title: str = Field(min_length=1, max_length=120)
    quality: Literal["draft", "final"]
    delivery: Literal["", "sr1080", "h3_1080"] = ""
    h3_confirmed: StrictBool = False
    reuse_draft_audio: bool = False
    # Absent on legacy clients and dry auditions. Whole-film clients send the director's plan.
    score: ColabOneDramaScore | None = None
    subtitles: ColabOneDramaSubtitles | None = None
    aspect_ratio: Literal["16:9", "9:16"] = "9:16"
    style: str = Field(default="", max_length=400)
    shots: list[ColabOneShortDramaShot] = Field(min_length=1, max_length=64)

    @model_validator(mode="before")
    @classmethod
    def portrait_subtitle_defaults(cls, data: Any) -> Any:
        # Match the studio preset for API requests that omit some or all style fields.
        # Do not enable subtitles on legacy requests or overwrite saved custom styling.
        if not isinstance(data, dict) or data.get("aspect_ratio", "9:16") != "9:16":
            return data
        subtitles = data.get("subtitles")
        if not isinstance(subtitles, dict):
            return data
        style = subtitles.get("style", {})
        if not isinstance(style, dict) or style.get("preset", "vertical_viral") != "vertical_viral":
            return data
        portrait = {
            "preset": "vertical_viral", "font_size": 84, "outline_color": "#090B10",
            "outline_width": 4.0, "shadow_depth": 2.0, "bg_opacity": 0.72,
            "margin_v_pct": 19.0, "max_chars_per_line": 11, "highlight_mode": "keyword",
            **style,
        }
        return {**data, "subtitles": {**subtitles, "style": portrait}}

    @model_validator(mode="after")
    def check_shots(self) -> ColabOneShortDramaSpec:
        if self.score:
            if self.score.cues and self.score.cues[-1].start > len(self.shots):
                raise ValueError("配乐段落超出了分镜范围")
            if self.score.remix_only and self.delivery == "h3_1080":
                raise ValueError("仅混音不会提交官方付费再生成，请使用初剪或 Colab 正式版")
        if self.subtitles and self.subtitles.repackage_only and self.delivery == "h3_1080":
            raise ValueError("仅重压字幕不会提交官方付费再生成，请使用初剪或 Colab 正式版")
        if self.delivery and self.quality != "final":
            raise ValueError("仅正式版可输出 1080P")
        if self.delivery == "h3_1080" and any(shot.motion_sheets for shot in self.shots):
            raise ValueError("官方再生成不支持独立运动参考，请选择 Colab 正式版或超分")
        if self.h3_confirmed != (self.delivery == "h3_1080"):
            raise ValueError("MiniMax 官方再生成需要单独确认本次费用")
        if self.reuse_draft_audio and self.quality != "final":
            raise ValueError("仅正式版可以沿用初剪原声")
        if len({shot.shot_id for shot in self.shots}) != len(self.shots):
            raise ValueError("短剧镜头编号重复")
        for i, shot in enumerate(self.shots):
            if not shot.continue_previous:
                continue
            if self.delivery == "h3_1080":
                raise ValueError("官方再生成不支持自动接续上镜，请选择 Colab 正式版或超分")
            if i == 0:
                raise ValueError("第一镜不能接续上镜")
            before = self.shots[i - 1]
            if before.kind not in ("shot", "reaction") or not before.cast_images:
                raise ValueError(f"第 {i + 1} 镜不能接续无人镜头或字幕卡")
            if before.scene and shot.scene and before.scene != shot.scene:
                raise ValueError(f"第 {i + 1} 镜不能跨场接续上镜")
            if set(before.cast_image_names) != set(shot.cast_image_names):
                raise ValueError(f"第 {i + 1} 镜接续上镜需要相同的出镜人物")
        return self


def colabone_short_drama_request(req: WorkflowRunRequest) -> tuple[ColabOneShortDramaSpec, set[str]]:
    episode = ColabOneShortDramaSpec.model_validate_json(str(req.overrides.get("pipeline.episode_json") or ""))
    if episode.delivery == "h3_1080":
        if (req.workflow_id != "short-drama-h3" or req.skip_auto_release
                or not req.minimax_api_key or not req.minimax_region):
            raise ValueError("请由机主在短剧片场配置 MiniMax API Key 后确认本次再生成")
    elif req.minimax_api_key or req.minimax_region:
        raise ValueError("仅 MiniMax 官方再生成可使用专用凭据")
    refs = [ref for shot in episode.shots for ref in (*shot.media(), *shot.motion_sheets)]
    if episode.subtitles and episode.subtitles.style.custom_font:
        refs.append(episode.subtitles.style.custom_font)
    return episode, _storyboard_input_ids(req, refs)


def colabone_anime_storyboard_input_ids(req: WorkflowRunRequest) -> set[str]:
    """Validate storyboard media references and include assets beyond the 32 input slots."""
    if str(req.overrides.get("pipeline.work_mode") or "").strip().lower() != "storyboard":
        return set()
    raw = str(req.overrides.get("pipeline.episode_json") or "").strip()
    if not raw:
        raise ValueError("整集分镜为空，请在分镜工作台同步分镜后再运行")
    episode = ColabOneAnimeEpisodeSpec.model_validate_json(raw)
    refs = []
    for scene in episode.scenes:
        refs.extend((scene.location_image, scene.bgm_audio))
    for shot in episode.shots:
        refs.extend((shot.start_keyframe, shot.end_keyframe, shot.scene_image, shot.custom_sfx_audio))
        refs.extend(shot.cast_images)
        for dialogue in shot.dialogues:
            refs.extend((dialogue.voice_ref_audio, dialogue.emotion_ref_audio))
    return _storyboard_input_ids(req, refs)


def _storyboard_input_ids(req: WorkflowRunRequest, refs: list[str]) -> set[str]:
    identities: set[str] = set()
    for value in refs:
        ref = value.strip()
        if not ref:
            continue
        if ref.startswith("input:"):
            identity = req.inputs.get(ref[6:])
            if not identity:
                raise ValueError("分镜素材引用已失效，请在分镜工作台重新同步素材")
        elif ref.startswith("input_id:"):
            identity = ref[9:]
            if not _ASSET_ID_RE.fullmatch(identity):
                raise ValueError("分镜素材 ID 不合法，请在分镜工作台重新同步素材")
        else:
            raise ValueError("分镜素材尚未上传，请在分镜工作台重新同步素材")
        identities.add(identity)
    return identities


class ColabOneAudioExtractPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    label: Literal[0, 1] = 1


class ColabOneAudioExtractVisualPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["none", "face_cards", "sam3_canvas"] = "none"
    frame_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    points: list[ColabOneAudioExtractPoint] = Field(default_factory=list, max_length=32)
    box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    text_hint: str = Field(default="", max_length=240)
    face_track_ids: list[str] = Field(default_factory=list, max_length=8)
    face_bboxes: list[list[float]] = Field(default_factory=list, max_length=8)

    @field_validator("box")
    @classmethod
    def _valid_box(cls, val: list[float] | None) -> list[float] | None:
        if val is None:
            return None
        x1, y1, x2, y2 = val
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError("画布框选坐标必须在 [0, 1] 范围内且满足 x1 < x2、y1 < y2")
        return val

    @field_validator("face_bboxes")
    @classmethod
    def _valid_face_bboxes(cls, val: list[list[float]]) -> list[list[float]]:
        out: list[list[float]] = []
        for b in val:
            if not isinstance(b, list) or len(b) != 4:
                raise ValueError("人物框坐标必须包含 4 个归一化数值")
            x1, y1, x2, y2 = [float(v) for v in b]
            if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
                raise ValueError("人物框坐标必须在 [0, 1] 范围内且满足 x1 < x2、y1 < y2")
            out.append([x1, y1, x2, y2])
        return out

    @field_validator("face_track_ids")
    @classmethod
    def _valid_face_ids(cls, val: list[str]) -> list[str]:
        out: list[str] = []
        for item in val:
            cleaned = str(item or "").strip()
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", cleaned):
                raise ValueError(f"非法的人物编号：{item!r}")
            if cleaned not in out:
                out.append(cleaned)
        return out


class ColabOneAudioExtractSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    scene_mode: Literal[
        "cinema_drama",
        "anime_voice",
        "music_mv",
        "universal_prompt",
    ] = "cinema_drama"
    quality_tier: Literal["high_fidelity", "ceiling_ensemble"] = "ceiling_ensemble"
    extraction_targets: Literal[
        "all_stems_and_speakers",
        "speakers_only",
        "gender_split",
        "target_speaker_ref",
        "visual_face_av_tse",
        "visual_sam3_audio",
        "text_prompt_sound",
        "instruments_6stem",
        "dialogue_bgm_sfx",
    ] = "all_stems_and_speakers"
    gender_filter: Literal["all", "male_only", "female_only", "split_both"] = "all"
    text_prompt: str = Field(default="", max_length=400)
    tse_engine: Literal["voiceprint_hybrid", "solospeech"] = "voiceprint_hybrid"
    start_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    end_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    dereverb_enabled: bool = True
    enhance_48k: bool = True
    super_res_48k: bool = True
    remove_crowd: bool = False
    auto_asr_golden: bool = True
    output_format: Literal["wav", "flac"] = "wav"
    max_speakers: int = Field(default=0, ge=0, le=20)
    window_seconds: float = Field(default=45.0, ge=15.0, le=120.0)
    visual_prompt: ColabOneAudioExtractVisualPrompt = Field(
        default_factory=ColabOneAudioExtractVisualPrompt
    )

    @model_validator(mode="after")
    def _valid_clip_range(self) -> ColabOneAudioExtractSpec:
        if self.end_sec > 0.0 and self.end_sec <= self.start_sec:
            raise ValueError("结束裁切时间必须大于开始裁切时间")
        return self


class ColabOneAudioExtractUploadInitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    filename: str = Field(min_length=1, max_length=255)
    total_size: int = Field(ge=1, le=MAX_MEDIA_EXTRACT_INPUT_BYTES)
    sha256: str = Field(default="", max_length=64)
    owner_scope: str = Field(default="host", max_length=80)

    @field_validator("owner_scope")
    @classmethod
    def _valid_owner_scope(cls, val: str) -> str:
        s = str(val or "host").strip()
        if not s:
            return "host"
        if not re.fullmatch(r"(?:host|share:[a-z0-9]{8,32})", s):
            raise ValueError("上传作用域标识格式不合法")
        return s

    @field_validator("sha256")
    @classmethod
    def _valid_sha(cls, val: str) -> str:
        s = val.strip().lower()
        if s and not re.fullmatch(r"[0-9a-f]{64}", s):
            raise ValueError("sha256 必须为 64 位十六进制字符串")
        return s


class ColabOneAudioExtractUploadChunkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    upload_id: str = Field(pattern=r"^[a-f0-9]{16,64}$")
    offset: int = Field(ge=0, le=MAX_MEDIA_EXTRACT_INPUT_BYTES)
    data: str = Field(min_length=1, max_length=9 * 1024 * 1024)


class ColabOneAudioExtractUploadFinishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    upload_id: str = Field(pattern=r"^[a-f0-9]{16,64}$")
    sha256: str = Field(default="", max_length=64)

    @field_validator("sha256")
    @classmethod
    def _valid_sha(cls, val: str) -> str:
        s = val.strip().lower()
        if s and not re.fullmatch(r"[0-9a-f]{64}", s):
            raise ValueError("sha256 必须为 64 位十六进制字符串")
        return s


class ColabOneAudioExtractProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    media_input_id: str = Field(pattern=r"^[a-f0-9]{16,64}$")
    start_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    end_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    detect_faces: bool = True
    max_keyframes: int = Field(default=8, ge=1, le=16)
    task_id: str = Field(default="", max_length=64)

    @model_validator(mode="after")
    def _valid_probe_range(self) -> ColabOneAudioExtractProbeRequest:
        if self.end_sec > 0.0 and self.end_sec <= self.start_sec:
            raise ValueError("结束裁切时间必须大于开始裁切时间")
        return self


class ColabOneAudioExtractSam3PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, hide_input_in_errors=True)
    media_input_id: str = Field(pattern=r"^[a-f0-9]{16,64}$")
    frame_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    points: list[ColabOneAudioExtractPoint] = Field(default_factory=list, max_length=32)
    box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    text_hint: str = Field(default="", max_length=240)
    hf_token: str = Field(default="", max_length=512, repr=False)
    task_id: str = Field(default="", max_length=64)

    @field_validator("hf_token")
    @classmethod
    def _valid_hf_token(cls, val: str) -> str:
        return validate_colabone_hf_token(val)

    @field_validator("box")
    @classmethod
    def _valid_preview_box(cls, val: list[float] | None) -> list[float] | None:
        if val is None:
            return None
        x1, y1, x2, y2 = val
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError("画布框选坐标必须在 [0, 1] 范围内且满足 x1 < x2、y1 < y2")
        return val

    @model_validator(mode="after")
    def _has_any_prompt(self) -> ColabOneAudioExtractSam3PreviewRequest:
        if not self.points and self.box is None and not self.text_hint.strip():
            raise ValueError("请至少提供一个画布标点、框选区域或文本提示")
        return self


def format_colabone_duration_zh(seconds: float, *, subsecond: bool = False) -> str:
    """Format elapsed seconds into a human-friendly Chinese duration string (秒 / 分 / 小时)."""
    try:
        val = float(seconds)
    except (TypeError, ValueError):
        return "0 秒"
    if not math.isfinite(val) or val <= 0.0:
        return "0.0 秒" if subsecond else "0 秒"

    if subsecond and val < 60.0:
        rounded_tenths = round(val, 1)
        if rounded_tenths < 60.0:
            return f"{rounded_tenths:.1f} 秒"
        return "1 分钟"

    total_seconds = int(round(val)) if subsecond else int(val)
    if total_seconds < 60:
        return f"{total_seconds} 秒"

    hours, rem = divmod(total_seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hours == 0:
        if secs == 0:
            return f"{mins} 分钟"
        return f"{mins} 分 {secs} 秒"
    if mins == 0 and secs == 0:
        return f"{hours} 小时"
    if secs == 0:
        return f"{hours} 小时 {mins} 分"
    return f"{hours} 小时 {mins} 分 {secs} 秒"
