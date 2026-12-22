"""Hugging Face metadata only: model weights are fetched exclusively by the GPU."""

from __future__ import annotations
import base64
from datetime import datetime, timezone
import json
import re
from urllib.parse import urlparse, parse_qs
import requests


class _HubAccessDeniedError(RuntimeError):
    """Raised when Hugging Face returns 401/403."""


class _HubRateLimitedError(RuntimeError):
    """Raised when Hugging Face returns 429."""

API = "https://huggingface.co/api/models"
SORTS = {"downloads": "downloads", "updated": "lastModified", "likes": "likes"}
MODALITIES = frozenset({"all", "text", "image", "video"})

_VIDEO_PIPELINES = frozenset(
    {
        "text-to-video",
        "image-to-video",
        "image-text-to-video",
        "video-to-video",
        "any-to-video",
    }
)
_MODALITY_SEARCH_PIPELINES: dict[str, tuple[str, ...]] = {
    "image": ("text-to-image", "image-to-image"),
    "video": (
        "text-to-video",
        "image-to-video",
        "image-text-to-video",
        "video-to-video",
    ),
}
_COMPOUND_CURSOR_PREFIX = "c1:"
_MAX_CURSOR_RUNES = 4096
_IMAGE_PIPELINES = frozenset(
    {
        "text-to-image",
        "image-to-image",
        "unconditional-image-generation",
        "inpainting",
    }
)
_TEXT_PIPELINES = frozenset(
    {
        "text-generation",
        "conversational",
        "image-text-to-text",
        "text2text-generation",
    }
)
_NON_CHAT_PIPELINES = frozenset(
    {
        "feature-extraction",
        "sentence-similarity",
        "fill-mask",
        "token-classification",
        "text-classification",
        "automatic-speech-recognition",
        "text-to-speech",
        "text-to-audio",
        "audio-classification",
        "image-classification",
        "object-detection",
    }
)
_MINIMAX_IMAGE_REPO_RE = re.compile(
    r"(?:^|[-_/.])minimax[-_]?h3[-_.]image(?:$|[-_/.])",
    re.I,
)
_VIDEO_REPO_RE = re.compile(
    r"(?:^|[-_/.])(?:minimax[-_]?h3|hyperflow[-_]?h3|fasth3|"
    r"wan2(?:\.\d+)?|wan[-_]?2|wan[-_]?animate|ltx[-_]?video|ltx[-_]?\d(?:\.\d+)?|ltxv|"
    r"hunyuan[-_]?video|cogvideox?|mochi[-_]?1|skyreels|seedvr2?|scail|"
    r"viggle|liveavatar|longcat[-_]?video|framepack|"
    r"animatediff|t2v|i2v|v2v)(?:$|[-_/.])",
    re.I,
)
_IMAGE_REPO_RE = re.compile(
    r"(?:^|[-_/.])(?:flux(?:\.?[123])?|sdxl|sd3(?:\.?5)?|stable[-_]?diffusion|"
    r"z[-_]?image|qwen[-_]?image|moss[-_]?image|minimax[-_]?h3[-_.]image|"
    r"hidream|lumina[-_]?image|kolors|pixart|"
    r"auraflow|chroma|kontext|omnigen)(?:$|[-_/.])",
    re.I,
)
_FAMILY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Qwen-Image", re.compile(r"(?:^|[-_/])qwen[-_]?image", re.I)),
    ("Qwen", re.compile(r"qwen|qwq", re.I)),
    ("DeepSeek", re.compile(r"deepseek", re.I)),
    ("GLM", re.compile(r"(?:^|[-_/])glm[-_.\d]|chatglm", re.I)),
    ("Gemma", re.compile(r"gemma", re.I)),
    ("Llama", re.compile(r"llama", re.I)),
    ("Mistral", re.compile(r"mistral|mixtral|pixtral|devstral|magistral", re.I)),
    ("MiniMax-H3", re.compile(r"(?:^|[-_/])(?:minimax[-_]?h3|hyperflow[-_]?h3|fasth3)", re.I)),
    ("FLUX", re.compile(r"(?:^|[-_/])flux(?:\.?[123]|[-_.]|$)", re.I)),
    ("Z-Image", re.compile(r"(?:^|[-_/])z[-_]?image", re.I)),
    ("MOSS-Image", re.compile(r"(?:^|[-_/])moss[-_]?image", re.I)),
    ("HiDream", re.compile(r"hidream", re.I)),
    ("Chroma", re.compile(r"(?:^|[-_/])chroma(?:[-_.]|$)", re.I)),
    ("Wan", re.compile(r"(?:^|[-_/])wan(?:2(?:\.\d+)?|[-_]?2|[-_]?animate|[-_]?1\.3b)", re.I)),
    ("LTX", re.compile(r"(?:^|[-_/])ltx(?:[-_]?(?:video|\d)|v)", re.I)),
    ("Hunyuan", re.compile(r"hunyuan", re.I)),
    ("SeedVR2", re.compile(r"(?:^|[-_/])seedvr2?", re.I)),
    ("SkyReels", re.compile(r"skyreels", re.I)),
    ("SCAIL", re.compile(r"(?:^|[-_/])scail", re.I)),
    ("LiveAvatar", re.compile(r"liveavatar", re.I)),
    ("Viggle", re.compile(r"(?:^|[-_/])viggle", re.I)),
    ("Mochi", re.compile(r"(?:^|[-_/])mochi(?:[-_.]|$)", re.I)),
)
_PARAMS_RE = re.compile(
    r"(?:^|[-_/.])(\d+(?:\.\d+)?[BM](?:-A\d+(?:\.\d+)?[BM])?)(?=$|[-_/.])",
    re.I,
)
_QUANT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<![A-Za-z0-9])(UD-(?:IQ|Q|TQ)\d[A-Za-z0-9_]*)(?![A-Za-z0-9])", re.I),
    re.compile(
        r"(?<![A-Za-z0-9])((?:IQ|Q|TQ)\d(?:_[01K](?:_[A-Za-z0-9]+)?|_[A-Za-z]{1,4}))(?![A-Za-z0-9])",
        re.I,
    ),
    re.compile(
        r"(?<![A-Za-z0-9])(EXL3|NVFP4|MXFP4(?:_MOE)?|MXFP8|FP8(?:_E4M3(?:FN)?|_E5M2)?|BF16|F16|F32)(?![A-Za-z0-9])",
        re.I,
    ),
    re.compile(r"(?<![A-Za-z0-9])(Q[2-8])(?![A-Za-z0-9])", re.I),
)


_SUBTABLE_QUANT_PREFIX_RE = re.compile(
    r"(?:^|[._-])(?:engram|ple|ngram)[._-]"
    r"(?:(?:ud[-_])?(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?|"
    r"mxfp[48]|nvfp4|fp8(?:_e4m3(?:fn)?|_e5m2)?|bf16|f16|f32|q[2-8])(?=$|[^a-z0-9])",
    re.I,
)
_SUBTABLE_QUANT_COMPACT_RE = re.compile(
    r"(?:^|[._-])(?:(?:iq|q|tq)\d(?:_[01k](?:_[a-z0-9]+)?|_[a-z]{1,4})?|"
    r"bf16|f16|f32|fp8|mxfp[48]|nvfp4|q[2-8])(?:ple|engram|ngram)(?=$|[^a-z0-9])",
    re.I,
)
_AUX_DRAFTER_DIR_RE = re.compile(r"^(?:dspark|dflash\d*|eagle\d*|draft|drafter|mtp)(?:[._-]|$)")
_AUX_DRAFTER_PRE_RE = re.compile(r"^(?:mtp|dflash\d*|dspark|eagle\d*|draft|drafter)(?:[._-]|\.gguf$)")
_AUX_DRAFTER_TOK_RE = re.compile(r"(?:^|[._-])(?:dspark|dflash\d*|eagle\d*|drafter)(?:[._-]|\.gguf$)")
_AUX_DRAFTER_SUF_RE = re.compile(r"[._-](?:draft|mtp)\.gguf$")
_AUX_PATCH_DIR_RE = re.compile(r"^patch(?:es)?(?:[._-]|$)")
_AUX_PATCH_PRE_RE = re.compile(r"^patch[._-]")
_AUX_PATCH_SUF_RE = re.compile(r"[._-]patch(?:[._-][a-z0-9_]+)*\.gguf$")
_AUX_PLE_PRE_RE = re.compile(r"^ple(?:[._-]|\.gguf$)")
_AUX_PLE_TOK_RE = re.compile(r"(?:^|[._-])ple(?:[._-]|\.gguf$)")
_AUX_ENGRAM_PRE_RE = re.compile(r"^engram(?:[._-]|\.gguf$)")
_AUX_ENGRAM_SUF_RE = re.compile(r"[._-]engram(?:[._-][a-z0-9_]+)*\.gguf$")


def _strip_subtable_quant_clauses(stem: str) -> str:
    cleaned = _SUBTABLE_QUANT_PREFIX_RE.sub("", stem)
    cleaned = _SUBTABLE_QUANT_COMPACT_RE.sub("", cleaned)
    return cleaned


def _match_quant_patterns(text: str) -> str:
    for pattern in _QUANT_PATTERNS:
        matches = pattern.findall(text)
        if matches:
            return matches[-1].upper()
    return ""


def extract_quantization(path: str) -> str:
    """Extract a normalized GGUF quantization label from a filename or parent directory.

    Sub-table quantization suffixes (e.g. -Engram-Q3_K, -BF16PLE) are ignored when a
    primary backbone quantization is present.
    """
    if not path:
        return "GGUF"
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    if not parts:
        return "GGUF"
    base = re.sub(r"(?:[-_]\d{5}-of-\d{5})?\.gguf$", "", parts[-1], flags=re.I)
    stripped = _strip_subtable_quant_clauses(base)
    if stripped != base:
        found = _match_quant_patterns(stripped)
        if found:
            return found
    found = _match_quant_patterns(base)
    if found:
        return found
    if len(parts) > 1:
        parent = "/".join(parts[:-1])
        stripped_parent = _strip_subtable_quant_clauses(parent)
        if stripped_parent != parent:
            found = _match_quant_patterns(stripped_parent)
            if found:
                return found
        found = _match_quant_patterns(parent)
        if found:
            return found
    return "GGUF"


_COLLECTION_URL_RE = re.compile(
    r"^https?://(?:www\.)?(?:huggingface\.co|hf\.co)/collections/([\w.-]+)/([\w.-]+)/?(?:\?[^#]*)?(?:#.*)?$",
    re.I,
)
_COLLECTION_SLUG_RE = re.compile(
    r"^collections/([\w.-]+)/([\w.-]+)/?$",
    re.I,
)
_COLLECTION_PART_RE = re.compile(r"^[\w.-]+$")


def _is_valid_collection_part(part: object) -> bool:
    return (
        isinstance(part, str)
        and bool(_COLLECTION_PART_RE.fullmatch(part))
        and part not in (".", "..")
    )


def parse_collection_query(raw: str) -> tuple[str, str] | None:
    """Parse a Hugging Face collection URL or collections/<owner>/<slug> shorthand."""
    trimmed = (raw or "").strip()
    if not trimmed:
        return None
    match = _COLLECTION_URL_RE.match(trimmed) or _COLLECTION_SLUG_RE.match(trimmed)
    if not match:
        return None
    owner, slug = match.group(1), match.group(2)
    if not _is_valid_collection_part(owner) or not _is_valid_collection_part(slug):
        return None
    return owner, slug


def classify_auxiliary_gguf(path: str) -> str:
    """Return a non-empty companion kind for non-runnable auxiliary GGUF artifacts, or ''."""
    parts = [p for p in (path or "").replace("\\", "/").lower().split("/") if p]
    if not parts:
        return ""
    dirs = parts[:-1]
    base = parts[-1]

    if re.search(
        r"(?:^|[._-])(?:mmproj|projector|vision[-_]?proj)(?:[._-]|\.gguf$)", base
    ) or any(d in ("vision", "mmproj") for d in dirs):
        return "vision"

    if (
        any(_AUX_DRAFTER_DIR_RE.search(d) for d in dirs)
        or _AUX_DRAFTER_PRE_RE.search(base)
        or _AUX_DRAFTER_TOK_RE.search(base)
        or _AUX_DRAFTER_SUF_RE.search(base)
    ):
        return "drafter"

    if (
        any(d in ("lora", "loras", "adapter", "adapters") for d in dirs)
        or re.match(r"^adapter(?:[._-]|\.gguf$)", base)
        or re.search(r"[._-]lora(?:[._-][a-z0-9_]+)*\.gguf$", base)
    ):
        return "lora"

    if (
        any(_AUX_PATCH_DIR_RE.search(d) for d in dirs)
        or _AUX_PATCH_PRE_RE.search(base)
        or _AUX_PATCH_SUF_RE.search(base)
    ):
        return "patch"

    if re.match(r"^imatrix(?:[._\d-]|\.gguf$)", base):
        return "imatrix"
    if re.search(r"[._-]imatrix(?:[._-]?(?:micro\d*|v\d+))?\.gguf$", base):
        stem = re.sub(r"\.gguf$", "", base)
        if extract_quantization(stem) == "GGUF":
            return "imatrix"

    if re.match(r"^(?:vocab|tokenizer)(?:[._-]|\.gguf$)", base):
        return "tokenizer"

    if (
        any(d in ("engram", "engrams", "ple") for d in dirs)
        or _AUX_PLE_PRE_RE.search(base)
        or _AUX_ENGRAM_PRE_RE.search(base)
    ):
        return "table"
    if _AUX_PLE_TOK_RE.search(base) or _AUX_ENGRAM_SUF_RE.search(base):
        stem = re.sub(r"(?:[-_]\d{5}-of-\d{5})?\.gguf$", "", base, flags=re.I)
        stripped = _strip_subtable_quant_clauses(stem)
        if not _match_quant_patterns(stripped):
            return "table"

    return ""


def is_auxiliary_gguf(path: str) -> bool:
    """Return True for non-runnable auxiliary GGUF artifacts (mmproj, imatrix, vocab, lora, patch, drafters, sidecar tables)."""
    return bool(classify_auxiliary_gguf(path))


def classify_modality(
    pipeline_tag: str = "", tags: list[str] | None = None, repo: str = ""
) -> str:
    """Classify a Hugging Face repo as text, image, or video."""
    pipeline = (pipeline_tag or "").strip().lower()
    if pipeline in _VIDEO_PIPELINES:
        return "video"
    if pipeline in _IMAGE_PIPELINES:
        return "image"
    if pipeline in _TEXT_PIPELINES:
        return "text"
    tag_set = {str(t).strip().lower() for t in (tags or []) if isinstance(t, str)}
    if tag_set & _VIDEO_PIPELINES:
        return "video"
    if tag_set & _IMAGE_PIPELINES:
        return "image"
    repo_name = (repo or "").strip()
    if _MINIMAX_IMAGE_REPO_RE.search(repo_name):
        return "image"
    if _VIDEO_REPO_RE.search(repo_name):
        return "video"
    if _IMAGE_REPO_RE.search(repo_name):
        return "image"
    return "text"


def infer_family(repo: str) -> str:
    """Infer a recognizable model family tag from a repository slug."""
    short = (repo or "").rsplit("/", 1)[-1]
    for label, pattern in _FAMILY_PATTERNS:
        if pattern.search(short):
            return label
    return ""


def infer_params(repo: str) -> str:
    """Infer a human-readable parameter scale badge (e.g. 27B, 125B-A6B) from repo slug."""
    short = (repo or "").rsplit("/", 1)[-1]
    match = _PARAMS_RE.search(short)
    return match.group(1).upper() if match else ""


def _collections_api_base() -> str:
    base = API.rstrip("/")
    if base.endswith("/api/models"):
        return base[: -len("/api/models")] + "/api/collections"
    return base + "/collections"


def _request_url(url, params=None, token="", session=None, collection_not_found=False):
    try:
        response = (session or requests).get(
            url,
            params=params,
            headers={"Authorization": "Bearer " + token} if token else {},
            timeout=20,
        )
        if response.status_code in (401, 403):
            raise _HubAccessDeniedError(
                "这个仓库需要访问权限，请在设置中保存有权限的 Hugging Face Token"
            )
        if response.status_code == 429:
            raise _HubRateLimitedError("Hugging Face 请求较多，请稍后重试")
        if collection_not_found and response.status_code == 404:
            raise RuntimeError("未找到对应的 Hugging Face 合集，请检查链接是否正确")
        response.raise_for_status()
        return response
    except requests.RequestException:
        raise RuntimeError("无法连接 Hugging Face，请检查网络后重试") from None


def request(path="", params=None, token="", session=None):
    return _request_url(API + path, params=params, token=token, session=session)


def _encode_compound_cursor(
    cursors: dict[str, str], priority_order: tuple[str, ...]
) -> str:
    if not cursors:
        return ""

    def _encode(mapping: dict[str, str]) -> str:
        if not mapping:
            return ""
        raw = json.dumps(mapping, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return _COMPOUND_CURSOR_PREFIX + base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    encoded = _encode(cursors)
    if len(encoded) <= _MAX_CURSOR_RUNES:
        return encoded
    trimmed: dict[str, str] = {}
    for p in priority_order:
        if p not in cursors:
            continue
        trimmed[p] = cursors[p]
        if len(_encode(trimmed)) > _MAX_CURSOR_RUNES:
            trimmed.pop(p, None)
    return _encode(trimmed)


def _decode_compound_cursor(cursor: str, allowed: tuple[str, ...]) -> dict[str, str]:
    payload = cursor[len(_COMPOUND_CURSOR_PREFIX) :]
    if not payload or not re.fullmatch(r"[A-Za-z0-9_-]+", payload):
        raise ValueError("搜索分页不合法")
    pad = "=" * (-len(payload) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(payload + pad).decode("utf-8"))
    except Exception:
        raise ValueError("搜索分页不合法") from None
    if not isinstance(decoded, dict) or not decoded:
        raise ValueError("搜索分页不合法")
    allowed_set = set(allowed)
    result: dict[str, str] = {}
    for k, v in decoded.items():
        if not isinstance(k, str) or k not in allowed_set or not isinstance(v, str) or not v.strip():
            raise ValueError("搜索分页不合法")
        result[k] = v
    return result


def _is_valid_hub_repo(repo: object) -> bool:
    if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return False
    owner, name = repo.split("/", 1)
    return owner not in (".", "..") and name not in (".", "..")


_SAFETENSORS_CONFIG_SUFFIXES = (
    ".json",
    ".txt",
    ".model",
    ".jinja",
    ".tiktoken",
    ".vocab",
    ".bpe",
    ".py",
)
_SAFETENSORS_CONFIG_IGNORE_PREFIXES = (
    "readme",
    "license",
    "notice",
    ".git",
)
_SAFETENSORS_QUANT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EXL3", re.compile(r"(?<![A-Za-z0-9])exl3(?![A-Za-z0-9])", re.I)),
    ("NVFP4", re.compile(r"(?<![A-Za-z0-9])nvfp4(?![A-Za-z0-9])", re.I)),
    ("MXFP4", re.compile(r"(?<![A-Za-z0-9])mxfp4(?![A-Za-z0-9])", re.I)),
    ("MXFP8", re.compile(r"(?<![A-Za-z0-9])mxfp8(?![A-Za-z0-9])", re.I)),
    ("FP8", re.compile(r"(?<![A-Za-z0-9])fp8(?:_e4m3(?:fn)?|_e5m2)?(?![A-Za-z0-9])", re.I)),
    ("AWQ", re.compile(r"(?<![A-Za-z0-9])awq(?![A-Za-z0-9])", re.I)),
    ("GPTQ", re.compile(r"(?<![A-Za-z0-9])gptq(?![A-Za-z0-9])", re.I)),
    ("INT4", re.compile(r"(?<![A-Za-z0-9])(?:w4a16|int4)(?![A-Za-z0-9])", re.I)),
    ("INT8", re.compile(r"(?<![A-Za-z0-9])(?:w8a8|int8)(?![A-Za-z0-9])", re.I)),
    ("BF16", re.compile(r"(?<![A-Za-z0-9])bf16(?![A-Za-z0-9])", re.I)),
    ("F16", re.compile(r"(?<![A-Za-z0-9])(?:fp16|f16)(?![A-Za-z0-9])", re.I)),
)


def infer_safetensors_quantization(repo: str, filename: str = "") -> str:
    """Infer normalized precision label for a Safetensors repository/checkpoint."""
    for text in (filename, repo):
        if not text:
            continue
        for label, pattern in _SAFETENSORS_QUANT_PATTERNS:
            if pattern.search(text):
                return label
    return "BF16"


def collect_safetensors_checkpoint_files(
    siblings: dict[str, dict],
) -> tuple[list[str], list[str]]:
    """Collect root Safetensors weight shards and allowlisted config/tokenizer files."""
    if not isinstance(siblings, dict) or "config.json" not in siblings:
        return [], []
    weights: list[str] = []
    configs: list[str] = []
    for name in sorted(siblings.keys()):
        if not name or name.startswith(".") or "/" in name:
            # Allow tokenizer-compat/* auxiliary files used by Qwen4 Safetensors repos.
            if not name.startswith("tokenizer-compat/"):
                continue
        low = name.lower()
        base = name.rsplit("/", 1)[-1].lower()
        if any(base.startswith(pref) for pref in _SAFETENSORS_CONFIG_IGNORE_PREFIXES):
            continue
        if "/" not in name and low.endswith(".safetensors"):
            if re.search(
                r"(?:^|[._-])(?:mmproj|projector|vision[-_]?proj|adapter|lora|dspark|dflash\d*|eagle\d*|drafter|draft|mtp)(?:[._-]|\.safetensors$)",
                base,
            ):
                continue
            weights.append(name)
        elif low.endswith(_SAFETENSORS_CONFIG_SUFFIXES):
            configs.append(name)
    return weights, configs


def _fetch_models_page(
    effective_query: str,
    sort: str,
    norm_modality: str,
    pipeline_tag: str,
    limit: int,
    cursor: str,
    token: str,
    session,
    model_format: str = "gguf",
) -> tuple[list[dict], str]:
    hf_filter = "safetensors" if model_format == "safetensors" else "gguf"
    params: dict = {
        "search": effective_query,
        "filter": hf_filter,
        "sort": SORTS[sort],
        "direction": -1,
        "limit": limit,
    }
    if pipeline_tag:
        params["pipeline_tag"] = pipeline_tag
    elif model_format == "safetensors" and norm_modality in ("text", "all"):
        params["pipeline_tag"] = "text-generation"
    if cursor:
        params["cursor"] = cursor
    response = request(params=params, token=token, session=session)
    try:
        items = response.json()
    except ValueError:
        raise RuntimeError("模型社区返回了无效结果") from None
    if not isinstance(items, list):
        raise RuntimeError("模型社区返回了无效结果")
    models = []
    for item in items:
        if not isinstance(item, dict):
            continue
        repo = item.get("id")
        if not _is_valid_hub_repo(repo):
            continue
        pipeline = str(item.get("pipeline_tag", "") or "")
        tags = item.get("tags") if isinstance(item.get("tags"), list) else []
        item_modality = classify_modality(pipeline, tags, repo)
        if norm_modality == "image":
            item_modality = "image"
        elif norm_modality == "video":
            item_modality = "video"
        elif norm_modality == "text":
            if item_modality != "text" or pipeline.strip().lower() in _NON_CHAT_PIPELINES:
                continue
        models.append(
            {
                "repo": repo,
                "downloads": item.get("downloads", 0),
                "likes": item.get("likes", 0),
                "updated": item.get("lastModified", ""),
                "gated": bool(item.get("gated")),
                "pipeline": pipeline,
                "modality": item_modality,
                "comfy_only": item_modality in ("image", "video"),
                "family": infer_family(repo),
                "params": infer_params(repo),
            }
        )
    next_url = response.links.get("next", {}).get("url", "")
    parsed = urlparse(next_url)
    next_cursor = ""
    if (
        parsed.scheme == "https"
        and parsed.netloc == "huggingface.co"
        and parsed.path == "/api/models"
    ):
        next_cursor = parse_qs(parsed.query).get("cursor", [""])[0]
    return models, next_cursor


def _parse_timestamp_sec(raw: str) -> tuple[bool, float]:
    text = str(raw or "").strip()
    if not text:
        return (False, 0.0)
    norm = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    norm = re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), norm)
    try:
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (True, dt.timestamp())
    except ValueError:
        return (False, 0.0)


def _sort_hub_models(models: list[dict], sort_key: str) -> None:
    if sort_key == "likes":
        models.sort(
            key=lambda m: (
                -(m.get("likes") or 0),
                -(m.get("downloads") or 0),
                m.get("repo", ""),
            )
        )
    elif sort_key == "updated":
        models.sort(
            key=lambda m: (
                -(m.get("downloads") or 0),
                m.get("repo", ""),
            )
        )

        def _updated_key(m: dict) -> tuple[bool, float, str]:
            raw = str(m.get("updated") or "")
            ok, ts = _parse_timestamp_sec(raw)
            return (True, ts, "") if ok else (False, 0.0, raw)

        models.sort(key=_updated_key, reverse=True)
    else:
        models.sort(
            key=lambda m: (
                -(m.get("downloads") or 0),
                -(m.get("likes") or 0),
                m.get("repo", ""),
            )
        )


def _fetch_collection(
    owner: str,
    slug: str,
    sort_key: str,
    token: str,
    session,
) -> dict:
    url = f"{_collections_api_base()}/{owner}/{slug}"
    response = _request_url(url, token=token, session=session, collection_not_found=True)
    try:
        obj = response.json()
    except ValueError:
        raise RuntimeError("模型社区返回了无效结果") from None
    if not isinstance(obj, dict):
        raise RuntimeError("模型社区返回了无效结果")
    raw_items = obj.get("items")
    if raw_items is None:
        raw_items = []
    elif not isinstance(raw_items, list):
        raise RuntimeError("模型社区返回了无效结果")

    models: list[dict] = []
    seen_idx: dict[str, int] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        item_type = str(item.get("type") or "").strip().lower()
        repo_type = str(item.get("repoType") or "").strip().lower()
        if not item_type and not repo_type:
            continue
        if (item_type and item_type != "model") or (repo_type and repo_type != "model"):
            continue
        repo = item.get("id")
        if not _is_valid_hub_repo(repo):
            continue
        pipeline = str(item.get("pipeline_tag", "") or "")
        tags = item.get("tags") if isinstance(item.get("tags"), list) else []
        item_modality = classify_modality(pipeline, tags, repo)
        entry = {
            "repo": repo,
            "downloads": item.get("downloads", 0),
            "likes": item.get("likes", 0),
            "updated": item.get("lastModified", ""),
            "gated": bool(item.get("gated")),
            "pipeline": pipeline,
            "modality": item_modality,
            "comfy_only": item_modality in ("image", "video"),
            "family": infer_family(repo),
            "params": infer_params(repo),
        }
        if repo in seen_idx:
            idx = seen_idx[repo]
            if (entry.get("downloads") or 0) > (models[idx].get("downloads") or 0):
                models[idx] = entry
        else:
            seen_idx[repo] = len(models)
            models.append(entry)

    _sort_hub_models(models, sort_key)

    canonical_slug = f"{owner}/{slug}"
    raw_slug = str(obj.get("slug") or "").strip()
    if "/" in raw_slug:
        s_owner, s_slug = raw_slug.split("/", 1)
        if _is_valid_collection_part(s_owner) and _is_valid_collection_part(s_slug):
            canonical_slug = f"{s_owner}/{s_slug}"
    title = str(obj.get("title") or "").strip() or slug
    owner_obj = obj.get("owner")
    owner_name = (
        str(owner_obj.get("name") or "").strip()
        if isinstance(owner_obj, dict)
        else ""
    ) or owner

    return {
        "models": models,
        "next_cursor": "",
        "collection": {
            "slug": canonical_slug,
            "title": title,
            "description": str(obj.get("description") or "").strip(),
            "owner": owner_name,
            "url": f"https://huggingface.co/collections/{owner}/{slug}",
            "total_items": len(models),
        },
    }


def search_models(
    query="",
    sort="downloads",
    cursor="",
    token="",
    session=None,
    modality="all",
    family="",
    model_format="gguf",
):
    if not isinstance(query, str) or len(query) > 200 or sort not in SORTS:
        raise ValueError("模型搜索条件不合法")
    if not isinstance(cursor, str) or len(cursor) > _MAX_CURSOR_RUNES:
        raise ValueError("搜索分页不合法")
    norm_modality = str(modality or "all").strip().lower()
    if norm_modality not in MODALITIES:
        raise ValueError("模型类型筛选条件不合法")
    norm_format = str(model_format or "gguf").strip().lower()
    if norm_format not in ("gguf", "safetensors"):
        raise ValueError("模型格式筛选条件不合法")
    if not isinstance(family, str) or len(family) > 64:
        raise ValueError("模型系列筛选条件不合法")
    clean_query = query.strip()
    parsed_collection = parse_collection_query(clean_query)
    if parsed_collection is not None:
        if cursor.startswith(_COMPOUND_CURSOR_PREFIX):
            raise ValueError("搜索分页不合法")
        if cursor:
            return {"models": [], "next_cursor": ""}
        return _fetch_collection(
            parsed_collection[0],
            parsed_collection[1],
            sort,
            token,
            session,
        )
    clean_family = family.strip()
    if clean_family and clean_family.lower() not in clean_query.lower():
        effective_query = f"{clean_family} {clean_query}".strip()
    else:
        effective_query = clean_query

    pipelines = _MODALITY_SEARCH_PIPELINES.get(norm_modality)
    if pipelines:
        limit = 10 if norm_modality == "video" else 15
        use_compound = True
        if not cursor:
            targets = [(p, "") for p in pipelines]
        elif cursor.startswith(_COMPOUND_CURSOR_PREFIX):
            cursor_map = _decode_compound_cursor(cursor, pipelines)
            targets = [(p, cursor_map[p]) for p in pipelines if p in cursor_map]
        else:
            use_compound = False
            targets = [(pipelines[0], cursor)]

        merged: list[dict] = []
        seen_idx: dict[str, int] = {}
        next_map: dict[str, str] = {}
        first_err: Exception | None = None
        succeeded = 0
        single_next = ""

        for p_tag, p_cursor in targets:
            try:
                page_models, page_next = _fetch_models_page(
                    effective_query,
                    sort,
                    norm_modality,
                    p_tag,
                    limit,
                    p_cursor,
                    token,
                    session,
                )
            except (_HubAccessDeniedError, _HubRateLimitedError):
                raise
            except RuntimeError as exc:
                if first_err is None:
                    first_err = exc
                if p_cursor:
                    next_map[p_tag] = p_cursor
                continue
            succeeded += 1
            if page_next:
                next_map[p_tag] = page_next
                single_next = page_next
            for m in page_models:
                repo = m["repo"]
                if repo in seen_idx:
                    idx = seen_idx[repo]
                    if (m.get("downloads") or 0) > (merged[idx].get("downloads") or 0):
                        merged[idx] = m
                else:
                    seen_idx[repo] = len(merged)
                    merged.append(m)

        if succeeded == 0 and first_err is not None:
            raise first_err

        _sort_hub_models(merged, sort)
        next_cursor = (
            _encode_compound_cursor(next_map, pipelines) if use_compound else single_next
        )
        return {"models": merged, "next_cursor": next_cursor}

    if cursor.startswith(_COMPOUND_CURSOR_PREFIX):
        raise ValueError("搜索分页不合法")

    models, next_cursor = _fetch_models_page(
        effective_query,
        sort,
        norm_modality,
        "",
        30 if norm_modality == "text" else 20,
        cursor,
        token,
        session,
        model_format=norm_format,
    )
    return {"models": models, "next_cursor": next_cursor}


def model_files(repo, token="", session=None):
    if not _is_valid_hub_repo(repo):
        raise ValueError("模型仓库不合法")
    resp = request("/" + repo + "/revision/main", {"blobs": "true"}, token, session)
    try:
        info = resp.json()
    except ValueError:
        raise RuntimeError("模型社区返回了无效结果") from None
    if not isinstance(info, dict):
        raise RuntimeError("模型社区返回了无效结果")
    revision = str(info.get("sha") or "")
    if not re.fullmatch(r"[a-fA-F0-9]{40}", revision):
        raise RuntimeError("模型社区未返回固定版本，请重试")
    pipeline = str(info.get("pipeline_tag", "") or "")
    tags = info.get("tags") if isinstance(info.get("tags"), list) else []
    item_modality = classify_modality(pipeline, tags, repo)
    siblings = {
        item["rfilename"]: item
        for item in (info.get("siblings") or [])
        if isinstance(item, dict) and isinstance(item.get("rfilename"), str) and item.get("rfilename")
    }
    gguf_candidates: list[tuple[dict, str, str]] = []
    companion_counts: dict[str, int] = {}
    companion_sample: dict[str, str] = {}
    seen_companion_mirrors: set[str] = set()

    def _record_companion(kind: str, filename: str) -> None:
        if kind not in ("vision", "drafter", "lora", "table", "patch"):
            return
        prev = companion_sample.get(kind)
        if prev is None or len(filename) < len(prev) or (len(filename) == len(prev) and filename < prev):
            companion_sample[kind] = filename
        lfs = (siblings.get(filename) or {}).get("lfs")
        if isinstance(lfs, dict):
            sha = lfs.get("sha256")
            if isinstance(sha, str) and re.fullmatch(r"[a-fA-F0-9]{64}", sha):
                mirror_key = f"{kind}|{filename.rsplit('/', 1)[-1].lower()}|{sha.lower()}"
                if mirror_key in seen_companion_mirrors:
                    return
                seen_companion_mirrors.add(mirror_key)
        companion_counts[kind] = companion_counts.get(kind, 0) + 1

    for name in siblings:
        if not name.lower().endswith(".gguf"):
            continue
        match = re.fullmatch(r"(.+)-(\d{5})-of-(\d{5})\.gguf", name, re.IGNORECASE)
        if match and match[2] != "00001":
            continue
        aux_kind = classify_auxiliary_gguf(name)
        if aux_kind:
            _record_companion(aux_kind, name)
            continue
        count = int(match[3]) if match else 1
        suffix = name[-5:]
        group = (
            [f"{match[1]}-{i:05d}-of-{count:05d}{suffix}" for i in range(1, count + 1)]
            if match and 1 <= count <= 128
            else [name]
        )
        metadata = [
            (siblings.get(path) or {}).get("lfs")
            if isinstance((siblings.get(path) or {}).get("lfs"), dict)
            else {}
            for path in group
        ]
        supported = 0 < count <= 128 and all(
            isinstance(m.get("size"), int)
            and not isinstance(m.get("size"), bool)
            and m.get("size", 0) > 0
            and isinstance(m.get("sha256"), str)
            and re.fullmatch(r"[a-fA-F0-9]{64}", m.get("sha256", ""))
            for m in metadata
        )
        quant = extract_quantization(name)
        valid_sizes = [
            m["size"]
            for m in metadata
            if isinstance(m.get("size"), int)
            and not isinstance(m.get("size"), bool)
            and m["size"] > 0
        ]
        entry: dict = {
            "filename": name,
            "format": "gguf",
            "size": sum(valid_sizes),
            "shards": count,
            "quantization": quant,
            "supported": bool(supported),
            "reason": "" if supported else "缺少完整分片或 SHA-256 元数据",
        }
        if supported and len(group) > 1 and len(valid_sizes) == len(group):
            entry["shard_sizes"] = valid_sizes
        fp = (
            ",".join(str(m["sha256"]).lower() for m in metadata)
            if supported and metadata
            else ""
        )
        gguf_candidates.append((entry, fp, name.rsplit("/", 1)[-1].lower()))

    gguf_candidates.sort(
        key=lambda item: (
            item[0]["filename"].count("/"),
            len(item[0]["filename"]),
            item[0]["filename"],
        )
    )
    files = []
    seen_mirrors: set[str] = set()
    for entry, fp, base_low in gguf_candidates:
        if fp:
            mirror_key = f"{base_low}|{fp}"
            if mirror_key in seen_mirrors:
                continue
            seen_mirrors.add(mirror_key)
        files.append(entry)
    if item_modality not in ("image", "video"):
        st_weights, st_configs = collect_safetensors_checkpoint_files(siblings)
        if st_weights:
            total_file_count = len(st_weights) + len(st_configs)
            st_supported = 0 < total_file_count <= 128
            st_total_size = 0
            st_shard_sizes: list[int] = []
            for path in st_weights:
                lfs = (siblings.get(path) or {}).get("lfs")
                if not isinstance(lfs, dict):
                    st_supported = False
                    continue
                sz = lfs.get("size")
                sha = lfs.get("sha256")
                if (
                    isinstance(sz, int)
                    and not isinstance(sz, bool)
                    and sz > 0
                    and isinstance(sha, str)
                    and re.fullmatch(r"[a-fA-F0-9]{64}", sha)
                ):
                    st_total_size += sz
                    if len(st_weights) > 1:
                        st_shard_sizes.append(sz)
                else:
                    st_supported = False
            for path in st_configs:
                item = siblings.get(path) or {}
                lfs = item.get("lfs") if isinstance(item.get("lfs"), dict) else {}
                sz = lfs.get("size") if isinstance(lfs.get("size"), int) and not isinstance(lfs.get("size"), bool) else item.get("size")
                if isinstance(sz, int) and not isinstance(sz, bool) and sz > 0:
                    st_total_size += sz
                else:
                    st_supported = False
            st_reason = ""
            if not st_supported:
                st_shard_sizes = []
                st_reason = (
                    "模型文件数量超过 128 个上限"
                    if total_file_count > 128
                    else "缺少完整分片或 SHA-256 元数据"
                )
            st_entry: dict = {
                "filename": st_weights[0],
                "format": "safetensors",
                "size": st_total_size,
                "shards": len(st_weights),
                "quantization": infer_safetensors_quantization(repo, st_weights[0]),
                "supported": bool(st_supported),
                "reason": st_reason,
            }
            if st_supported and len(st_shard_sizes) > 1:
                st_entry["shard_sizes"] = st_shard_sizes
            files.append(st_entry)
    companions = [
        {
            "kind": kind,
            "count": companion_counts[kind],
            "filename": companion_sample[kind],
        }
        for kind in ("vision", "drafter", "lora", "table", "patch")
        if companion_counts.get(kind, 0) > 0
    ]
    result = {
        "repo": repo,
        "revision": revision,
        "pipeline": pipeline,
        "modality": item_modality,
        "comfy_only": item_modality in ("image", "video"),
        "family": infer_family(repo),
        "params": infer_params(repo),
        "files": sorted(files, key=lambda f: (f["size"], f["filename"])),
    }
    if companions:
        result["companions"] = companions
    return result
