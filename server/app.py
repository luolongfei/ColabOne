"""Authenticated remote API. Never run this on the desktop for normal operation."""

from __future__ import annotations
import asyncio
import hmac
import json
import os
import threading
import time
from pathlib import Path
from typing import Annotated, Literal
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, Depends, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from common.comfyui import (
    ColabOneWorkflowAutoReleaseRequest,
    ComfyCanvasConfig,
    ComfyTtsPreviewPrefetchRequest,
    ComfyTtsPreviewRequest,
    WorkflowImportRequest,
    WorkflowRunRequest,
    validate_colabone_hf_token,
)
from common.files import atomic_json
from common.live_studio import (
    ColabOneLiveAvatarSaveRequest,
    ColabOneLiveBuildPackRequest,
    ColabOneLiveClipUploadRequest,
    ColabOneLiveDrivingUploadRequest,
    ColabOneLiveExternalLLMTestRequest,
    ColabOneLiveSessionConfig,
    ColabOneLiveStartRequest,
)
from common.models import ModelSpec
from common.public_api import (
    ColabOneCompactionPolicy,
    ColabOnePublicConfig,
    ColabOneReasoningPolicy,
)
from server.runtime import ColabOneRuntime, ColabOneConflictError, _scrub_secret_text


class ColabOneDownloadRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True, allow_inf_nan=False)
    hf_token: str = Field(default="", max_length=512, repr=False)
    threads: Literal[16, 32] = 16
    load: bool = False
    context_length: int | None = Field(default=None, ge=512, le=1048576)
    temperature: float | None = Field(default=None, ge=0, le=2)
    engine: Literal["auto", "seppia", "strata", "sglang", "llama_cpp"] | None = None
    speculative_mode: Literal["auto", "dflash2", "mtp", "off"] | None = None
    kv_cache_mode: Literal["auto", "bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0"] | None = None
    parallel_slots: int | None = Field(default=None, ge=0, le=64)

    @field_validator("hf_token")
    @classmethod
    def valid_hf_token(cls, value: str) -> str:
        return validate_colabone_hf_token(value)


class ColabOneConfigureRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    idle_minutes: int = Field(default=30, ge=0, le=240)
    idle_countdown_seconds: int = Field(default=60, ge=10, le=300)
    deadline: float = Field(default=0, ge=0)
    release_mode: Literal["idle", "never", "cu_limit"] | None = None


class ColabOneActivityRequest(BaseModel):
    hold_seconds: int = Field(default=0, ge=0, le=330)


class ColabOneLoadOptions(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    context_length: int | None = Field(default=None, ge=512, le=1048576)
    temperature: float | None = Field(default=None, ge=0, le=2)
    engine: Literal["auto", "seppia", "strata", "sglang", "llama_cpp"] | None = None
    speculative_mode: Literal["auto", "dflash2", "mtp", "off"] | None = None
    kv_cache_mode: Literal["auto", "bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0"] | None = None
    parallel_slots: int | None = Field(default=None, ge=0, le=64)


class ColabOneModelApiIdRequest(BaseModel):
    api_id: str = Field(default="", max_length=120)


class ColabOneComfyInputUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    data: str = Field(max_length=98 * 1024**2)


class ColabOneFashionInspectHandsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, allow_inf_nan=False)
    data: str = Field(min_length=16, max_length=36 * 1024 * 1024, repr=False)
    audience: str = Field(default="auto", max_length=64)


class ColabOneClearWorkflowQueueRequest(BaseModel):
    task_ids: list[str] | None = None


class ColabOneResetInstanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    keep_outputs: bool = False


class ColabOneFashionModelGenRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True, allow_inf_nan=False)
    task_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    step: Literal["hero", "views"] = "hero"
    engine: Literal["colab_qwen21", "colab_flux2"] = "colab_qwen21"
    precision_mode: Literal["auto", "bf16", "int8", "fp8"] = "auto"
    prompt: str = Field(default="", max_length=8000)
    aspect_preset: str = Field(default="3:4", max_length=32)
    width: int = Field(default=1152, ge=512, le=2048)
    height: int = Field(default=1536, ge=512, le=2048)
    steps: int | None = Field(default=None, ge=10, le=50)
    count: int = Field(default=2, ge=1, le=4)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    audience: str = Field(default="", max_length=64)
    hero_data_url: str = Field(default="", max_length=36 * 1024 * 1024, repr=False)
    hero_filename: str = Field(default="hero_anchor.png", max_length=255)
    views: list[Literal["front", "side", "back", "closeup", "full_body", "auto"]] = Field(default_factory=list, max_length=6)
    view_prompts: dict[
        Literal["front", "side", "back", "closeup", "full_body", "auto"],
        Annotated[str, Field(max_length=8000)],
    ] = Field(default_factory=dict, max_length=6)
    hf_token: str = Field(default="", max_length=512, repr=False)

    @field_validator("hf_token")
    @classmethod
    def valid_hf_token(cls, value: str) -> str:
        return validate_colabone_hf_token(value)

    @model_validator(mode="after")
    def valid_generation_inputs(self):
        if self.step == "hero" and not self.prompt.strip():
            raise ValueError("模特生成提示词不能为空")
        if self.step == "views" and not self.hero_data_url.strip():
            raise ValueError("缺少正面定妆锚点图")
        return self


class _ColabOneDisconnectCancelEvent(threading.Event):
    """threading.Event that also calls request_cancel() on a bound ColabOneTask."""

    def __init__(self) -> None:
        super().__init__()
        self._bind_lock = threading.Lock()
        self._task = None

    def bind_task(self, task) -> None:
        with self._bind_lock:
            self._task = task
            already = self.is_set()
        if already and task is not None:
            task.request_cancel()

    def trigger_cancel(self) -> None:
        self.set()
        with self._bind_lock:
            task = self._task
        if task is not None:
            task.request_cancel()


def create_colabone_app(runtime, token, background=False):
    if not token or len(token) < 24:
        raise ValueError("Remote API requires a strong control token")

    @asynccontextmanager
    async def lifespan(_app):
        if background:
            threading.Thread(target=runtime.detect_location, daemon=True).start()
            runtime.start_background()
        yield

        def _mark_stopping() -> None:
            with runtime.lock:
                runtime.stopping.set()

        await asyncio.to_thread(_mark_stopping)
        try:
            def _is_task_running(t) -> bool:
                t_lock = getattr(t, "lock", None)
                if t_lock is not None:
                    with t_lock:
                        val = getattr(t, "state", getattr(t, "status", ""))
                else:
                    val = getattr(t, "state", getattr(t, "status", ""))
                return val in ("running", "queued")

            if callable(getattr(runtime, "clear_comfyui_workflow_queue", None)):
                try:
                    await asyncio.to_thread(runtime.clear_comfyui_workflow_queue)
                except Exception:
                    pass

            def _snapshot_running_tasks():
                with runtime.lock:
                    return [t for t in runtime.tasks.values() if _is_task_running(t)]

            running_tasks = await asyncio.to_thread(_snapshot_running_tasks)
            for task in running_tasks:
                try:
                    if callable(getattr(runtime, "cancel_task", None)):
                        await asyncio.to_thread(runtime.cancel_task, task.id)
                    else:
                        await asyncio.to_thread(task.request_cancel)
                except Exception:
                    pass
            if running_tasks:
                deadline = time.monotonic() + 5.0
                while await asyncio.to_thread(
                    lambda: any(_is_task_running(t) for t in running_tasks)
                ):
                    if time.monotonic() >= deadline:
                        break
                    await asyncio.sleep(0.1)
        except Exception:
            pass
        try:
            await asyncio.to_thread(runtime.public_api.shutdown)
        finally:
            try:
                def _stop_live_and_comfy() -> None:
                    live = getattr(runtime, "live", None)
                    if live is not None:
                        live_lock = getattr(runtime, "_live_lifecycle_lock", None)
                        try:
                            if live_lock is not None:
                                with live_lock:
                                    live.stop()
                            else:
                                live.stop()
                        except Exception:
                            pass
                    comfy_lock = getattr(runtime, "_comfy_lifecycle_lock", None)
                    if comfy_lock is not None:
                        with comfy_lock:
                            runtime.comfy.stop_server()
                    else:
                        runtime.comfy.stop_server()

                await asyncio.to_thread(_stop_live_and_comfy)
            finally:
                def _flush_drive_and_stop_engine() -> None:
                    try:
                        with runtime.sync_lock:
                            has_pending = bool(runtime._dirty_seq) or (
                                callable(getattr(runtime, "_has_pending_drive_tombstones", None))
                                and runtime._has_pending_drive_tombstones()
                            )
                            if (
                                runtime.drive.available()
                                and runtime.drive_restored
                                and has_pending
                            ):
                                try:
                                    runtime._sync_to_drive()
                                except Exception:
                                    pass
                            # Do not flush_and_unmount native Colab DriveFS during normal
                            # SIGTERM (e.g., hot-upgrade via vm_update.py); prepare_release()
                            # unmounts DriveFS right before VM termination.
                            if runtime.drive.mode != "colab_drivefs":
                                was_headless_active = runtime.drive.available()
                                if was_headless_active and not getattr(runtime, "release_prepared", False):
                                    write_marker = getattr(runtime, "_write_headless_drive_marker", None)
                                    if callable(write_marker):
                                        write_marker()
                                else:
                                    clear_marker = getattr(runtime, "_clear_headless_drive_marker", None)
                                    if callable(clear_marker):
                                        clear_marker()
                                runtime.drive.unmount()
                            else:
                                clear_marker = getattr(runtime, "_clear_headless_drive_marker", None)
                                if callable(clear_marker):
                                    clear_marker()
                    finally:
                        try:
                            runtime._stop_engine()
                        finally:
                            close_http = getattr(runtime, "close_http_sessions", None)
                            if callable(close_http):
                                close_http()

                await asyncio.to_thread(_flush_drive_and_stop_engine)

    app = FastAPI(
        title="ColabOne",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    config_file_lock = threading.Lock()
    expected_auth = ("Bearer " + token).encode("utf-8")

    async def authorize(authorization: str = Header(default="")):
        if not hmac.compare_digest(authorization.encode("utf-8"), expected_auth):
            raise HTTPException(401, "Unauthorized")

    @app.exception_handler(ColabOneConflictError)
    async def conflict(_, exc):
        return JSONResponse(status_code=409, content={"detail": _scrub_secret_text(str(exc))})

    @app.exception_handler(KeyError)
    async def missing(_, exc):
        return JSONResponse(status_code=404, content={"detail": "资源不存在"})

    @app.exception_handler(ValueError)
    async def invalid(_, exc):
        return JSONResponse(status_code=400, content={"detail": _scrub_secret_text(str(exc))})

    @app.exception_handler(RequestValidationError)
    async def request_invalid(_, _exc):
        return JSONResponse(status_code=422, content={"detail": "请求参数格式不合法"})

    @app.exception_handler(RuntimeError)
    async def runtime_error(_, exc):
        return JSONResponse(
            status_code=502, content={"detail": _scrub_secret_text(str(exc))[:300]}
        )

    @app.get("/health")
    def health():
        return {"ok": True, "version": "0.1.0"}

    async def reject_if_resetting():
        if getattr(runtime, "resetting", False):
            raise ColabOneConflictError("实例正在重置，请稍候")

    auth = [Depends(authorize)]
    auth_mut = [Depends(authorize), Depends(reject_if_resetting)]

    @app.get("/api/v1/service-health", dependencies=auth)
    async def service_health():
        # Keep this independent of model locks, telemetry and the sync worker
        # pool so long inference/control requests do not starve supervision.
        return {
            "runtime_id": runtime.runtime_id,
            "pid": os.getpid(),
            "stopping": runtime.stopping.is_set(),
            "releasing": runtime.quiescing,
        }

    @app.get("/api/v1/status", dependencies=auth)
    def status(fast: bool = False):
        if fast:
            try:
                return runtime.status(fast=True)
            except TypeError:
                return runtime.status()
        return runtime.status()

    @app.get("/api/v1/snapshot", dependencies=auth)
    def snapshot():
        live_avatars = runtime.live.list_avatars()
        live_driving_motions = runtime.live.list_driving_motions()
        try:
            rt_status = runtime.status(
                _live_avatars=live_avatars,
                _live_driving_motions=live_driving_motions,
            )
        except TypeError:
            rt_status = runtime.status()
        return {
            "runtime": rt_status,
            "models": runtime.list_models(),
            "workflows": runtime.comfy.store.list_workflows(),
            "comfy_outputs": runtime.comfy.store.list_outputs(),
            "tts_engines": runtime.comfy.list_tts_engines(),
            "live_avatars": live_avatars,
            "live_driving_motions": live_driving_motions,
            "live_catalog": runtime.live.catalog_summary(),
        }

    @app.post("/api/v1/public-api/start", dependencies=auth_mut)
    def public_start(body: ColabOnePublicConfig):
        return runtime.public_api.start(body.model_dump())

    @app.post("/api/v1/public-api/stop", dependencies=auth_mut)
    def public_stop():
        return runtime.public_api.stop()

    @app.post("/api/v1/public-api/compaction", dependencies=auth_mut)
    def public_compaction_policy(body: ColabOneCompactionPolicy):
        return runtime.public_api.update_compaction_policy(body.model_dump())

    @app.post("/api/v1/public-api/reasoning", dependencies=auth_mut)
    def public_reasoning_policy(body: ColabOneReasoningPolicy):
        return runtime.public_api.update_reasoning_policy(body.model_dump())

    @app.get("/api/v1/public-api/compaction-detail/{request_id}", dependencies=auth)
    def public_compaction_detail(request_id: str):
        try:
            return runtime.public_api.get_compaction_detail(request_id)
        except KeyError:
            raise HTTPException(404, "压缩详情不存在或已过期") from None

    @app.post("/api/v1/configure", dependencies=auth)
    def configure(body: ColabOneConfigureRequest):
        guard_config_persisted = False
        effective_mode = body.release_mode
        if effective_mode is None:
            effective_mode = "never" if body.idle_minutes <= 0 else "idle"
        effective_idle = 0 if effective_mode in ("never", "cu_limit") else max(1, body.idle_minutes)
        with runtime.lock:
            runtime.idle_minutes = effective_idle
            runtime.idle_countdown_seconds = body.idle_countdown_seconds
            runtime.deadline = body.deadline
            runtime.release_mode = effective_mode
            runtime.colabone_log_release("configured")
        cfg_env = os.environ.get("COLABONE_REMOTE_CONFIG", "")
        if cfg_env:
            cfg_path = Path(cfg_env)
            with config_file_lock:
                with runtime.lock:
                    idle_minutes = runtime.idle_minutes
                    idle_countdown_seconds = runtime.idle_countdown_seconds
                    deadline = runtime.deadline
                    release_mode = getattr(runtime, "release_mode", "idle")
                try:
                    if not cfg_path.is_symlink() and cfg_path.is_file():
                        data = json.loads(cfg_path.read_text(encoding="utf-8"))
                        if isinstance(data, dict):
                            # Skip disk rewrite when guard fields already match, and omit
                            # fsync when updating: the Colab VM is ephemeral and os.replace
                            # provides atomic same-kernel visibility to the release guard
                            # without stalling behind heavy /content writeback queues.
                            changed = (
                                data.get("idle_minutes") != idle_minutes
                                or data.get("idle_countdown_seconds") != idle_countdown_seconds
                                or data.get("deadline") != deadline
                                or data.get("release_mode") != release_mode
                            )
                            if changed:
                                data["idle_minutes"] = idle_minutes
                                data["idle_countdown_seconds"] = idle_countdown_seconds
                                data["deadline"] = deadline
                                data["release_mode"] = release_mode
                                atomic_json(cfg_path, data, sync=False)
                            guard_config_persisted = True
                            runtime.colabone_log_release("guard_config_persisted", deadline=deadline, mode=release_mode, idle_minutes=idle_minutes)
                        else:
                            runtime.colabone_log_release("guard_config_invalid")
                    else:
                        runtime.colabone_log_release("guard_config_unavailable")
                except (OSError, ValueError) as exc:
                    runtime.colabone_log_release("guard_config_write_failed", error_type=type(exc).__name__)
        else:
            runtime.colabone_log_release("guard_config_unavailable")
        return {"ok": True, "guard_config_persisted": guard_config_persisted, "server_time": time.time()}

    @app.post("/api/v1/activity", dependencies=auth)
    def activity(body: ColabOneActivityRequest):
        return runtime.touch(body.hold_seconds)

    @app.post("/api/v1/drive/connect", dependencies=auth_mut)
    def drive_connect():
        return runtime.connect_drive()

    @app.post("/api/v1/drive/sync", dependencies=auth_mut)
    def drive_sync():
        return runtime.sync_drive()

    @app.get("/api/v1/models", dependencies=auth)
    def models():
        return runtime.list_models()

    @app.post("/api/v1/models", dependencies=auth_mut)
    def add(body: ModelSpec):
        return runtime.add_model(body.model_dump())

    @app.post("/api/v1/models/{model_id}/download", dependencies=auth_mut)
    def download(model_id: str, body: ColabOneDownloadRequest):
        options = body.model_dump(
            include={
                "context_length",
                "temperature",
                "engine",
                "speculative_mode",
                "kv_cache_mode",
                "parallel_slots",
            },
            exclude_none=True,
        )
        return runtime.download(
            model_id,
            body.hf_token,
            body.threads,
            load=body.load,
            options=options or None,
        )

    @app.post("/api/v1/models/{model_id}/load", dependencies=auth_mut)
    def load(model_id: str, body: ColabOneLoadOptions = ColabOneLoadOptions()):
        return runtime.load(model_id, body.model_dump(exclude_none=True))

    @app.post("/api/v1/models/{model_id}/api-id", dependencies=auth_mut)
    def update_model_api_id(model_id: str, body: ColabOneModelApiIdRequest):
        return runtime.update_model_api_id(model_id, body.api_id)

    @app.post("/api/v1/unload", dependencies=auth_mut)
    def unload():
        runtime.unload()
        return {"ok": True}

    @app.delete("/api/v1/models/{model_id}", dependencies=auth_mut)
    def delete(model_id: str):
        runtime.delete(model_id)
        return {"ok": True}

    @app.post("/api/v1/comfyui/start", dependencies=auth_mut)
    def comfyui_start():
        return runtime.start_comfyui()

    @app.post("/api/v1/comfyui/stop", dependencies=auth_mut)
    def comfyui_stop():
        runtime.stop_comfyui()
        return {"ok": True}

    @app.post("/api/v1/comfyui/free", dependencies=auth_mut)
    def comfyui_free():
        return runtime.free_comfyui()

    @app.post("/api/v1/comfyui/canvas/start", dependencies=auth_mut)
    def comfyui_canvas_start(body: ComfyCanvasConfig):
        runtime.touch()
        if runtime.comfy.is_running():
            return runtime.comfy.start_canvas(body.model_dump())
        return runtime.comfy.canvas.start(body.model_dump())

    @app.post("/api/v1/comfyui/canvas/stop", dependencies=auth_mut)
    def comfyui_canvas_stop():
        return runtime.comfy.stop_canvas()

    @app.get("/api/v1/comfyui/canvas/url", dependencies=auth)
    def comfyui_canvas_url():
        runtime.touch()
        return runtime.comfy.canvas_url()

    @app.get("/api/v1/comfyui/tts-engines", dependencies=auth)
    def comfyui_tts_engines():
        return runtime.comfy.list_tts_engines()

    @app.post("/api/v1/comfyui/tts-preview", dependencies=auth_mut)
    def comfyui_tts_preview(body: ComfyTtsPreviewRequest):
        return runtime.preview_comfyui_tts(body.model_dump())

    @app.post("/api/v1/comfyui/tts-preview/prefetch", dependencies=auth_mut)
    def comfyui_tts_preview_prefetch(body: ComfyTtsPreviewPrefetchRequest):
        return runtime.prefetch_comfyui_tts_previews(body.model_dump())

    @app.post("/api/v1/comfyui/tts-preview/prefetch/cancel", dependencies=auth_mut)
    def comfyui_tts_preview_prefetch_cancel():
        return runtime.cancel_comfyui_tts_preview_prefetch()

    @app.get("/api/v1/comfyui/tts-previews/{preview_id}", dependencies=auth)
    def comfyui_tts_preview_get(
        preview_id: str,
        offset: int = Query(default=0, ge=0),
        length: int = Query(default=0, ge=0, le=512 * 1024),
    ):
        with runtime.lock:
            if runtime.quiescing or runtime.stopping.is_set():
                raise ColabOneConflictError("实例正在准备释放")
            if getattr(runtime, "resetting", False):
                raise ColabOneConflictError("实例正在重置，请稍候")
            runtime.touch()
        return runtime.comfy.get_tts_preview(preview_id, offset=offset, length=length)

    @app.get("/api/v1/comfyui/workflows", dependencies=auth)
    def comfyui_workflows():
        return runtime.comfy.store.list_workflows()

    @app.post("/api/v1/comfyui/workflows", dependencies=auth_mut)
    def comfyui_save_workflow(body: WorkflowImportRequest):
        runtime.touch()
        return runtime.comfy.store.save_workflow(body)

    @app.delete("/api/v1/comfyui/workflows/{workflow_id}", dependencies=auth_mut)
    def comfyui_delete_workflow(workflow_id: str):
        runtime.touch()
        runtime.comfy.store.delete_workflow(workflow_id)
        runtime._mark_dirty("workflow:" + workflow_id)
        return {"ok": True}

    @app.post("/api/v1/comfyui/inputs", dependencies=auth_mut)
    def comfyui_upload_input(body: ColabOneComfyInputUpload):
        runtime.touch()
        return runtime.comfy.store.save_input(body.filename, body.data)

    @app.post("/api/v1/comfyui/run", dependencies=auth_mut)
    def comfyui_run(body: WorkflowRunRequest):
        return runtime.run_comfyui_workflow(body)

    @app.post("/api/v1/comfyui/fashion/model-generate", dependencies=auth_mut)
    async def comfyui_fashion_model_generate(body: ColabOneFashionModelGenRequest, request: Request):
        cancelled = _ColabOneDisconnectCancelEvent()
        cancel_sent = False
        worker = asyncio.create_task(asyncio.to_thread(
            runtime.run_fashion_model_generation, body.model_dump(), cancel_event=cancelled,
        ))
        # Consume a thread result even if ASGI cancels its request coroutine first.
        worker.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        try:
            while not worker.done():
                if not cancel_sent and await request.is_disconnected():
                    cancel_sent = True
                    await asyncio.to_thread(cancelled.trigger_cancel)
                await asyncio.wait({worker}, timeout=0.25)
            return await worker
        finally:
            # A cancelled ASGI request must not leave a detached GPU/download job running.
            if not worker.done() and not cancel_sent:
                cancel_sent = True
                cancelled.trigger_cancel()

    @app.post("/api/v1/comfyui/fashion/inspect-hands", dependencies=auth_mut)
    def comfyui_fashion_inspect_hands(body: ColabOneFashionInspectHandsRequest):
        import tempfile
        from server.comfyui import _decode_input_b64, _normalize_image_bytes

        runtime.touch()
        raw = _decode_input_b64(body.data, 24 * 1024 * 1024)
        png_bytes = _normalize_image_bytes(raw)
        with tempfile.TemporaryDirectory(prefix="colabone-hand-inspect-") as tmp_dir:
            img_path = Path(tmp_dir) / "inspect.png"
            img_path.write_bytes(png_bytes)
            guard = getattr(getattr(runtime.comfy, "fashion_tryon", None), "hand_guard", None)
            if guard is None:
                return {"backend": "unavailable", "hands": []}
            return guard.inspect_image_hand_audit_dict(
                img_path, model_audience=body.audience or "auto"
            )

    async def _run_cancellable_anime_action(action: str, payload: dict, request: Request):
        cancelled = _ColabOneDisconnectCancelEvent()
        cancel_sent = False
        worker = asyncio.create_task(
            asyncio.to_thread(
                runtime.run_anime_gpu_action, action, payload, cancel_event=cancelled
            )
        )
        worker.add_done_callback(
            lambda done: None if done.cancelled() else done.exception()
        )
        try:
            while not worker.done():
                if not cancel_sent and await request.is_disconnected():
                    cancel_sent = True
                    await asyncio.to_thread(cancelled.trigger_cancel)
                await asyncio.wait({worker}, timeout=0.25)
            return await worker
        finally:
            if not worker.done() and not cancel_sent:
                cancel_sent = True
                cancelled.trigger_cancel()

    @app.post("/api/v1/comfyui/anime/cast-generate", dependencies=auth_mut)
    async def comfyui_anime_cast_generate(request: Request, body: dict = Body(default={})):
        return await _run_cancellable_anime_action("cast_generate", dict(body or {}), request)

    @app.post("/api/v1/comfyui/anime/keyframe-generate", dependencies=auth_mut)
    async def comfyui_anime_keyframe_generate(request: Request, body: dict = Body(default={})):
        return await _run_cancellable_anime_action("keyframe_generate", dict(body or {}), request)

    @app.post("/api/v1/comfyui/anime/keyframe-edit", dependencies=auth_mut)
    async def comfyui_anime_keyframe_edit(request: Request, body: dict = Body(default={})):
        return await _run_cancellable_anime_action("keyframe_edit", dict(body or {}), request)

    @app.get("/api/v1/comfyui/anime/cache", dependencies=auth)
    def comfyui_anime_cache_status():
        return runtime.get_anime_cache_status()

    @app.post("/api/v1/comfyui/anime/cache/clear", dependencies=auth_mut)
    def comfyui_anime_cache_clear(body: dict = Body(default={})):
        return runtime.clear_anime_cache(dict(body or {}))

    async def _run_cancellable_audio_extract_action(
        action: str, payload: dict, request: Request
    ):
        cancelled = _ColabOneDisconnectCancelEvent()
        cancel_sent = False
        worker = asyncio.create_task(
            asyncio.to_thread(
                runtime.run_audio_extract_action, action, payload, cancel_event=cancelled
            )
        )
        worker.add_done_callback(
            lambda done: None if done.cancelled() else done.exception()
        )
        try:
            while not worker.done():
                if not cancel_sent and await request.is_disconnected():
                    cancel_sent = True
                    await asyncio.to_thread(cancelled.trigger_cancel)
                await asyncio.wait({worker}, timeout=0.25)
            return await worker
        finally:
            if not worker.done() and not cancel_sent:
                cancel_sent = True
                cancelled.trigger_cancel()

    @app.post("/api/v1/comfyui/audio_extract/upload/init", dependencies=auth_mut)
    def comfyui_audio_extract_upload_init(body: dict = Body(default={})):
        return runtime.audio_extract_upload_init(dict(body or {}))

    @app.post("/api/v1/comfyui/audio_extract/upload/chunk", dependencies=auth_mut)
    def comfyui_audio_extract_upload_chunk(body: dict = Body(default={})):
        return runtime.audio_extract_upload_chunk(dict(body or {}))

    @app.post("/api/v1/comfyui/audio_extract/upload/finish", dependencies=auth_mut)
    def comfyui_audio_extract_upload_finish(body: dict = Body(default={})):
        return runtime.audio_extract_upload_finish(dict(body or {}))

    @app.post("/api/v1/comfyui/audio_extract/probe", dependencies=auth_mut)
    async def comfyui_audio_extract_probe(request: Request, body: dict = Body(default={})):
        return await _run_cancellable_audio_extract_action("probe", dict(body or {}), request)

    @app.post("/api/v1/comfyui/audio_extract/sam3_preview", dependencies=auth_mut)
    async def comfyui_audio_extract_sam3_preview(request: Request, body: dict = Body(default={})):
        return await _run_cancellable_audio_extract_action("sam3_preview", dict(body or {}), request)

    @app.get("/api/v1/comfyui/audio_extract/cache", dependencies=auth)
    def comfyui_audio_extract_cache_status():
        return runtime.get_audio_extract_cache_status()

    @app.post("/api/v1/comfyui/audio_extract/cache/clear", dependencies=auth_mut)
    def comfyui_audio_extract_cache_clear(body: dict = Body(default={})):
        return runtime.clear_audio_extract_cache(dict(body or {}))

    @app.post("/api/v1/comfyui/queue/clear", dependencies=auth_mut)
    def comfyui_clear_queue(
        body: ColabOneClearWorkflowQueueRequest | None = Body(default=None),
    ):
        task_ids = body.task_ids if body is not None else None
        return runtime.clear_comfyui_workflow_queue(task_ids=task_ids)

    @app.post("/api/v1/comfyui/auto-release", dependencies=auth_mut)
    def comfyui_auto_release(body: ColabOneWorkflowAutoReleaseRequest):
        return runtime.set_comfyui_auto_release(body.enabled)

    @app.get("/api/v1/comfyui/outputs/{output_id}/asset", dependencies=auth)
    def comfyui_output_asset(
        output_id: str,
        offset: int = Query(default=0, ge=0),
        length: int = Query(default=512 * 1024, ge=1, le=512 * 1024),
    ):
        runtime.touch()
        return runtime.comfy.store.asset(output_id, offset, length)

    @app.post("/api/v1/comfyui/outputs/{output_id}/export-drive", dependencies=auth_mut)
    def comfyui_export_output_drive(output_id: str):
        return runtime.export_comfy_output_to_drive(output_id)

    @app.delete("/api/v1/comfyui/outputs/{output_id}", dependencies=auth_mut)
    def comfyui_delete_output(
        output_id: str,
        runtime_only: bool = Query(default=False),
    ):
        runtime.touch()
        runtime.comfy.store.delete_output(output_id, runtime_only=runtime_only)
        if not runtime_only:
            runtime._mark_dirty("comfy_output:" + output_id)
        return {"ok": True}

    @app.get("/api/v1/live/status", dependencies=auth)
    def live_status():
        return runtime.live.status()

    @app.get("/api/v1/live/catalog", dependencies=auth)
    def live_catalog():
        return runtime.live.catalog_summary()

    @app.post("/api/v1/live/vram-check", dependencies=auth)
    def live_vram_check(body: ColabOneLiveSessionConfig):
        return runtime.live_check_vram(body.model_dump())

    @app.post("/api/v1/live/start", dependencies=auth_mut)
    def live_start(body: ColabOneLiveStartRequest):
        return runtime.start_live_studio(body.model_dump())

    @app.post("/api/v1/live/stop", dependencies=auth_mut)
    def live_stop():
        return runtime.stop_live_studio()

    @app.post("/api/v1/live/session-token", dependencies=auth_mut)
    def live_session_token():
        return runtime.live_session_token()

    @app.post("/api/v1/live/companion-ticket", dependencies=auth_mut)
    def live_companion_ticket():
        return runtime.live_companion_ticket()

    @app.post("/api/v1/live/companion-disconnect", dependencies=auth_mut)
    def live_companion_disconnect():
        return runtime.live_companion_disconnect()

    @app.post("/api/v1/live/llm-test", dependencies=auth)
    def live_llm_test(body: ColabOneLiveExternalLLMTestRequest):
        return runtime.live_test_external_llm(body.model_dump())

    @app.get("/api/v1/live/avatars", dependencies=auth)
    def live_avatars():
        return runtime.live.list_avatars()

    @app.post("/api/v1/live/avatars", dependencies=auth_mut)
    def live_save_avatar(body: ColabOneLiveAvatarSaveRequest):
        return runtime.save_live_avatar(body.model_dump())

    @app.post("/api/v1/live/avatars/build-pack", dependencies=auth_mut)
    def live_build_avatar_pack(body: ColabOneLiveBuildPackRequest):
        return runtime.build_live_avatar_pack(body.model_dump())

    @app.delete("/api/v1/live/avatars/{avatar_id}", dependencies=auth_mut)
    def live_delete_avatar(avatar_id: str):
        runtime.delete_live_avatar(avatar_id)
        return {"ok": True}

    @app.post("/api/v1/live/avatars/{avatar_id}/clips", dependencies=auth_mut)
    def live_upload_avatar_clip(avatar_id: str, body: ColabOneLiveClipUploadRequest):
        return runtime.upload_live_avatar_clip(avatar_id, body.model_dump())

    @app.get("/api/v1/live/driving-motions", dependencies=auth)
    def live_driving_motions():
        return runtime.live.list_driving_motions()

    @app.post("/api/v1/live/driving-motions", dependencies=auth_mut)
    def live_upload_driving_motion(body: ColabOneLiveDrivingUploadRequest):
        return runtime.upload_live_driving_motion(body.model_dump())

    @app.delete("/api/v1/live/driving-motions/{motion_id}", dependencies=auth_mut)
    def live_delete_driving_motion(motion_id: str):
        runtime.delete_live_driving_motion(motion_id)
        return {"ok": True}

    @app.get("/api/v1/tasks/{task_id}/poll", dependencies=auth)
    def poll(task_id: str, after: int = 0):
        with runtime.lock:
            task = runtime.tasks.get(task_id)
        if task is None:
            raise KeyError(task_id)
        with task.lock:
            return {"events": task.events[max(0, after) :], "state": task.state}

    @app.get("/api/v1/tasks/{task_id}/events", dependencies=auth)
    async def events(task_id: str, request: Request, after: int = 0):
        def _lookup_task():
            with runtime.lock:
                return runtime.tasks.get(task_id)

        task = await asyncio.to_thread(_lookup_task)
        if task is None:
            raise KeyError(task_id)

        def _read_task_events(cur: int):
            with task.lock:
                return list(task.events[cur:]), len(task.events), task.state

        async def stream():
            cursor = max(0, after)
            while True:
                if runtime.stopping.is_set() or await request.is_disconnected():
                    break
                batch, total, state = await asyncio.to_thread(_read_task_events, cursor)
                for event in batch:
                    cursor = event["seq"]
                    yield f"id: {cursor}\nevent: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
                if state not in ("running", "queued") and cursor >= total:
                    break
                if runtime.stopping.is_set() or await request.is_disconnected():
                    break
                yield ": heartbeat\n\n"
                await asyncio.sleep(0.15)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    @app.delete("/api/v1/tasks/{task_id}", dependencies=auth)
    def cancel(task_id: str):
        snap = runtime.cancel_task(task_id)
        return {"ok": True, "task": snap}

    @app.get("/api/v1/reset/preview", dependencies=auth)
    def reset_preview():
        return runtime.preview_reset()

    @app.post("/api/v1/reset", dependencies=auth)
    def reset_instance(body: ColabOneResetInstanceRequest | None = Body(default=None)):
        keep_outputs = bool(body.keep_outputs) if body is not None else False
        return runtime.reset_instance(keep_outputs=keep_outputs)

    @app.post("/api/v1/prepare-release", dependencies=auth)
    def prepare_release(auto: bool = False):
        try:
            return runtime.prepare_release(auto=auto)
        except Exception as exc:
            raise HTTPException(409, _scrub_secret_text(str(exc))[:300]) from None

    return app


def create_colabone_uvicorn_server(
    runtime,
    app,
    *,
    host: str = "127.0.0.1",
    port: int = 7860,
    timeout_graceful_shutdown: int = 5,
):
    import uvicorn

    uvicorn_config = uvicorn.Config(
        app,
        host=host,
        port=port,
        access_log=False,
        timeout_graceful_shutdown=timeout_graceful_shutdown,
    )

    class ColabOneUvicornServer(uvicorn.Server):
        def handle_exit(self, sig, frame):
            stopping = getattr(runtime, "stopping", None)
            if stopping is not None and hasattr(stopping, "set"):
                stopping.set()
            return super().handle_exit(sig, frame)

    return ColabOneUvicornServer(uvicorn_config)


if __name__ == "__main__":
    config = json.loads(
        Path(os.environ["COLABONE_REMOTE_CONFIG"]).read_text(encoding="utf-8")
    )
    runtime = ColabOneRuntime(
        Path(config["root"]), Path(__file__).resolve().parents[1] / "catalog"
    )
    runtime.deadline = config.get("deadline", 0)
    if "idle_minutes" in config and config["idle_minutes"] is not None:
        runtime.idle_minutes = int(config["idle_minutes"])
    if config.get("release_mode") in ("idle", "never", "cu_limit"):
        runtime.release_mode = str(config["release_mode"])
    elif runtime.idle_minutes <= 0:
        runtime.release_mode = "never"
    if runtime.release_mode in ("never", "cu_limit"):
        runtime.idle_minutes = 0
    elif runtime.idle_minutes <= 0:
        runtime.idle_minutes = 30
    if config.get("idle_countdown_seconds"):
        runtime.idle_countdown_seconds = int(config["idle_countdown_seconds"])
    app = create_colabone_app(runtime, config["token"], background=True)
    create_colabone_uvicorn_server(runtime, app).run()
