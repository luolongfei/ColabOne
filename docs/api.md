# Remote API v1

`/health` is the only unauthenticated route on the control service (`127.0.0.1:7860`). All `/api/v1/*` requests require `Authorization: Bearer <per-runtime token>` on the runtime loopback interface, reached through authenticated Colab kernel RPC. Credentials are not returned to the frontend.

| Method | Route | Behavior |
|---|---|---|
| GET | `/api/v1/snapshot` | Runtime (including `protocol: 7`, `capabilities`, `resources`, `idle`, `public_api`, `comfyui`), `models`, `workflows`, `comfy_outputs`, and `tts_engines` in one control request |
| GET | `/api/v1/status` | Runtime identity, `protocol: 7`, `capabilities` (core flags `public_api`, `comfyui`, `comfyui_hf_token`, `comfyui_drive_export`, `comfyui_tts_preview`, plus active feature flags declared in `server/app.py`), `active_engine`, live `resources` telemetry (`gpu`, `memory`, `disk`, `cpu`, `history`), `idle` countdown, `loaded_model`, `public_api`, `comfyui`, and task state; does not reset idle |
| POST | `/api/v1/configure` | Unified configurable idle auto-release timeout (default 30 min; presets `15 min`, `30 min`, `45 min`, `1 hr`, `2 hr`); single-launch `max_cu` budget deadline removed |
| POST | `/api/v1/activity` | Explicit trusted user interaction that resets the idle auto-release countdown; never called by polling |
| POST | `/api/v1/drive/connect` | Attach and restore `ColabOne_Drive/workspace` via mounted official Colab DriveFS (`colab_drivefs`) or headless quota-project `rclone` |
| POST | `/api/v1/drive/sync` | Synchronize dirty `models.json`, `/workflows/**`, and `/comfyui-outputs/**` to `ColabOne_Drive/workspace` |
| GET / POST | `/api/v1/models` | List current remote GGUF installation state / add a validated `ModelSpec` |
| POST | `/api/v1/models/{id}/download` | Start remote verified GGUF download; 16 or 32 threads (default 16), optional transient Hugging Face token, and optional `load=true` with `context_length` / `temperature` |
| POST | `/api/v1/models/{id}/load` | Load downloaded GGUF files into `llama-server` (`127.0.0.1:8081`); accepts optional `context_length` and `temperature`; stops ComfyUI first to enforce strict VRAM mutual exclusion |
| POST | `/api/v1/unload` | Stop `llama-server`, preserving cached weights |
| DELETE | `/api/v1/models/{id}` | Delete only this model's remote weight directory |
| POST | `/api/v1/public-api/start` | Start the separate LLM OpenAI gateway (`127.0.0.1:7861`) and its Cloudflared tunnel |
| POST | `/api/v1/public-api/stop` | Revoke public API access, stop its tunnel, and cancel active public jobs |
| GET | `/api/v1/tasks/{id}/events?after=N` | SSE with monotonic IDs and incremental task/log/progress events |
| GET | `/api/v1/tasks/{id}/poll?after=N` | Incremental event batch and task state; reconnect from cursor |
| DELETE | `/api/v1/tasks/{id}` | Cooperatively cancel the task (download, load, or queued ComfyUI workflow run) |
| POST | `/api/v1/prepare-release` | Stop Public API and ComfyUI engine/canvas tunnel, cancel and await running tasks, and flush `ColabOne_Drive` before unassigning |

`ModelSpec` (`common/models.py`) includes a safe ID, display metadata, `kind: "chat"`, context length, temperature, resource hint, and a list of Hugging Face GGUF files (`role` is `"model"` or `"shard"`, strictly `.gguf`). Each file specifies `owner/repo`, a full 40-char commit SHA, a relative GGUF path, file size, and a 64-char SHA-256 digest. Unknown fields (including executable code) are rejected. The first shard (`role: "model"`) is the sole model entrypoint.

Task states are `running`, `completed`, `cancelled`, and `failed`. Resource conflicts return `409`; missing IDs return `404`; invalid manifests return `422`; invalid tokens return `401`; bad parameters return `400`. Runtime `stopped`, `starting`, `disconnected`, and `releasing` are desktop lifecycle states; a network failure never implies release.

Go services exposed to the frontend are generated in `frontend/src/colabOneBridge.ts` (`ColabOneDesktop` in `console/main.go` and `console/comfyui.go`): `Snapshot`, `Command`, `SetAppearance`, `ReadClipboard` (user-triggered paste), `WriteClipboard`, `OpenURL` (allowlisted HTTPS only), `ExportWorkflowOutput(id)` (native save dialog accepting only a 32-hex artifact ID, bounded 512 KiB chunks, max 512 MiB, allowlisted extensions, full SHA-256 verification, and atomic rename), and `OpenComfyCanvas(target)` (`"window"` or `"browser"`, fetching the authenticated HTTPS `/_colabone_auth?token=...` URL exclusively from the trusted in-process Go controller). The controller executes directly inside the pure Go desktop binary over typed MyGo IPC and exposes no local HTTP server. No command accepts arbitrary shell code.

Runtime `/api/v1/status` (and `/api/v1/snapshot` `runtime`) returns:
- `protocol: 7` and `capabilities` (core flags `public_api`, `comfyui`, `comfyui_hf_token`, `comfyui_drive_export`, `comfyui_tts_preview`, plus all active feature flags declared in `server/app.py` and verified by `tests/test_go_python_contracts.py` for multi-engine LLMs, Live Studio, Fashion Studio, Anime Drama, Short Drama H3, and Audio Extraction), plus `active_engine` (`""`, `"llama"`, or `"comfyui"`).
- `resources` (collected by `ColabOneResourceSampler` in `server/telemetry.py` and rendered on the desktop by `ResourceMonitor.vue` as ColabOne real-time hardware charts in **2×2 Grid** or **4-Row Wide** layouts): `gpu` (utilization and VRAM usage/capacity), `memory` (system RAM parsed from `/proc/meminfo`), `disk` (filesystem capacity/usage plus live I/O throughput rates from `/proc/diskstats`), `cpu` (utilization computed from `/proc/stat`), and a 60-sample rolling `history` time series.
- `idle`: unified configurable idle auto-release countdown state (`phase`, `remaining_seconds`, `countdown_seconds`, `idle_seconds`, `server_time`) defaulting to **30 min** (selectable options: `15 min`, `30 min`, `45 min`, `1 hr`, `2 hr` from either the **Devices** dropdown or **Settings**). Single-launch CU budgets (`max_cu`) and mandatory per-runtime budget deadlines are no longer used; active downloads, VRAM loads, Public API inference, and ComfyUI queue or Native Canvas requests pause the countdown, while trusted user interaction resets it via `runtime.activity` (`POST /api/v1/activity`).

Desktop snapshots also report live account billing state—active vs. idle billing status, hourly CU burn rate (`CU/hr`), remaining CU balance, and human-friendly estimated remaining runtime (days & hours, e.g., `~2d 4h`)—surfaced in both the persistent top bar and the **Devices** overview card. Task `download` telemetry includes `downloaded_bytes`, `total_bytes`, `speed_bps`, `eta_seconds`, `elapsed_seconds`, `resumed_bytes`, `threads`, `connections`, `phase`, `filename`, and file counts. Bounded task `logs` carry monotonic sequence IDs; the desktop deduplicates them independently of progress updates.

Core desktop commands (`ColabOneDesktop.Command`) include:
- Runtime & account: `account.refresh`, `runtime.start`, `runtime.select`, `runtime.release`, `runtime.release.preview`, `runtime.release.all`, `runtime.upgrade` (in-place control-service update to protocol `>= 7` when idle with no running task, loaded model, or active engine), `runtime.activity`, `settings.save`, `drive.connect`, `drive.setup_headless`, `drive.cancel`, `drive.sync`, `task.cancel`, `logs.clear`.
- Model picker (**Select Model**): `hub.search`, `hub.files`, `hub.install`, `model.import`, `model.download`, `model.load`, `model.unload`, `model.delete`, `model.common`, `model.remove_local`, `common_repo.save`, `common_repo.remove`.

## Public inference API (LLM OpenAI gateway)

This is a **separate** ASGI application (`server/public_api.py`) on remote `127.0.0.1:7861`, fronted by Cloudflared. Management remains on private `127.0.0.1:7860`; none of `/api/v1/*`, login flows, file management, or ComfyUI routes exist on the public LLM gateway. `/health` reveals only a random gateway instance identifier for tunnel verification. Every inference route requires `Authorization: Bearer <API Key>`; there is no loopback bypass, query-string key, or anonymous mode. CORS allows Bearer-based clients (`GET`, `POST`) without cookies.

Use the desktop **Public API** page to configure and enable a remotely managed Named Tunnel (your fixed public HTTPS domain plus your Cloudflare install command or tunnel token; temporary `trycloudflare.com` Quick Tunnels are not supported). Configure the public hostname's HTTP service target as `http://127.0.0.1:7861`. Interactive Cloudflare Access login prevents programmatic API clients from connecting. The page reports **Live** only after the public `/health` identity matches, anonymous `/v1/models` is rejected, and the authenticated model list succeeds. Verification repeats every 20 seconds; transient failures report **Reconnecting**. The API key is distinct from the internal control token, stored in the OS credential store, and sent only to the remote GPU. Explicit copy or reveal returns it to the desktop UI; snapshots and logs omit both the API key and the tunnel token. Key rotation disables the remote gateway first, so a failed revocation cannot be mistaken for success.

| Method | Public route | Contract |
|---|---|---|
| GET | `/health` | Unauthenticated gateway identity (`service`, random `instance`) for tunnel verification |
| GET | `/v1/models` / `/v1/models/{id}` | OpenAI model list & detail for the **currently loaded chat model plus the `colabone/auto` routing alias** (`kind: "chat"`, active `context_length`, `default_reasoning_level` / `supported_reasoning_levels`, and Codex-compatible `models` catalog entries) |
| POST | `/v1/chat/completions` | OpenAI Chat Completions (`system`/`developer`/`user`/`assistant`/`tool` messages, string or text-part arrays, `tools`, `tool_choice`, `parallel_tool_calls`, `response_format`, `stream`, `stream_options`, `max_tokens`/`max_completion_tokens`, sampling params) with policy-driven 4-stage context compaction (pinned checkpoint reuse, semantic tool pruning, 6-section anchored summarization, safety clamp) |
| POST | `/v1/responses` | OpenAI Responses API (`wire_api = "responses"` for Codex & OpenAI SDKs): `instructions`, string/item `input`, `function` & `custom`/`apply_patch` tools, reasoning summaries, SSE lifecycle events (`response.created` … `response.completed`/`incomplete`/`failed`), `compaction`/`compaction_summary` replay with multi-user replay guard, inline `context_management` compaction, policy-driven overflow compaction with incremental prefix summary caching (reporting pre-compaction `usage.input_tokens` so Codex auto-compact triggers cleanly), and bounded in-memory `previous_response_id` |
| GET / DELETE | `/v1/responses/{id}` | Retrieve or delete a stored response from the bounded in-memory cache (cleared when the API stops) |
| POST | `/v1/responses/compact` | Codex / OpenAI context compaction (`object: "response.compaction"`): CJK-aware chunked 6-section structured summarization within the active model's `context_length` (with middle-history digest condensation and adaptive shrink retry on overflow), returning bounded verbatim retained user messages plus a trailing stateless portable `type: "compaction"` item (`encrypted_content`) and token `usage` |

Legacy built-in desktop chat/image/video endpoints (`/api/v1/turns`, `/api/v1/conversations`, `/v1/images/generations`, `/v1/jobs`) have been removed. Vision/audio inputs (`image_url`, `input_image`, `input_audio`) and model download/switch routes are rejected without echoing request bodies. Gateway compaction policy defaults to `mode = "auto"` and `trigger_pct = 75` (configurable live from the desktop **Public API** page across `auto`, `prune_only`, and `off`, with trigger watermark `55%` to `90%`). Send `X-ColabOne-Auto-Compact: auto | prune_only | off` to override the gateway policy per request; when `off` (or when `prune_only` cannot fit the prompt after semantic tool pruning), the gateway returns OpenAI-standard `context_length_exceeded` directly (`HTTP 400` for non-streaming or `response.failed` with `error.code = "context_length_exceeded"` for streaming Responses). For Codex CLI, stagger `model_auto_compact_token_limit` ~5% below the gateway trigger watermark so Codex runs native `/compact` first while the gateway serves as a fallback safety net. HTTP `401` = invalid key, `400` = invalid parameters or `context_length_exceeded`, `409` = wrong/unloaded model or GPU busy (including when ComfyUI owns VRAM), `413` = body exceeds 16 MiB, `503` = disabled gateway, and `504` = timeout or client disconnect. Errors use an `error.message` envelope.

Both SSE streaming (`stream=true`) and non-streaming (`stream=false`) requests are supported over the fixed-domain Named Tunnel. Non-streaming requests enforce a wait deadline and cancel unfinished work on timeout or disconnect; streaming cancels on disconnect. Active inference and compaction requests pause the idle auto-release countdown (default 30 min) while running.

Example (replace model ID with the loaded GGUF model):

```python
import os
from openai import OpenAI

client = OpenAI(base_url="https://YOUR-HOST/v1", api_key=os.environ["COLABONE_API_KEY"])
stream = client.responses.create(
    model="YOUR-GGUF-MODEL",
    input="Hello",
    stream=True,
)
for event in stream:
    if event.type == "response.output_text.delta":
        print(event.delta, end="", flush=True)
```

Control-only routes: `POST /api/v1/public-api/start` accepts `mode` (`"named"`), `domain`, `tunnel_token`, and `api_key`; `POST /api/v1/public-api/stop` revokes access and cancels public jobs; `POST /api/v1/public-api/compaction` (gated by capability `public_api_compaction_v2`) hot-updates gateway compaction `mode` and `trigger_pct` without restarting the tunnel; `GET /api/v1/public-api/compaction-detail/{request_id}` returns the bounded on-demand structured summary and pre-compaction context outline (never embedded in polled status snapshots). Neither start nor stop starts a GPU. Runtime snapshot `public_api` carries state, mode (`"named"`), URL, last public probe, request counts, active `compaction_policy`, aggregate `compaction_stats`, lightweight per-request compaction stage/duration metadata, and bounded redacted lifecycle logs. Desktop commands are `api.save`, `api.start`, `api.stop`, `api.key` (explicit reveal/copy only), `api.rotate`, `api.compaction.save`, and `api.compaction.detail`.

## ComfyUI workflow studio and native canvas (protocol 7)

Protocol `7` adds remote-only **ComfyUI** (`v0.50.0`, commit `908b255d84823bcd8449ce149bdd1ef3706a6490`, GPL-3.0) on loopback `127.0.0.1:8188` plus an authenticated Native Canvas HTTP + WebSocket reverse proxy on `127.0.0.1:8189`. `llama-server` (`8081`) and `ComfyUI` (`8188`) are strictly mutually exclusive on GPU VRAM; starting ComfyUI unloads any loaded LLM while retaining cached weights. Active ComfyUI queue runs, pack downloads, and Native Canvas proxy traffic pause the idle auto-release countdown (default 30 min).

All `/api/v1/comfyui/*` routes live on the private control service (`127.0.0.1:7860`) and require the per-runtime control Bearer token. Live ComfyUI engine and canvas status is included in `/api/v1/status` and `/api/v1/snapshot`, and output records (`comfy_outputs`) are returned in `/api/v1/snapshot`:

| Method | Route | Behavior |
|---|---|---|
| POST | `/api/v1/comfyui/start` | Install (on first run) and launch remote ComfyUI on `127.0.0.1:8188`, unloading `llama-server` first |
| POST | `/api/v1/comfyui/stop` | Stop ComfyUI (`8188`) and its authenticated canvas proxy/tunnel (`8189`), preserving cached models and synced Drive data |
| POST | `/api/v1/comfyui/free` | Ask running ComfyUI to free GPU VRAM and unload cached models without stopping the ComfyUI process |
| POST | `/api/v1/comfyui/canvas/start` | Start the authenticated HTTP + WebSocket reverse proxy (`127.0.0.1:8189` to `127.0.0.1:8188`) and fixed-domain Named Cloudflared tunnel (`ComfyCanvasConfig`: `mode: "named"`, `domain` + `tunnel_token`) with a random session token exchanged at `/_colabone_auth?token=<token>` for an `HttpOnly` session cookie |
| POST | `/api/v1/comfyui/canvas/stop` | Stop the canvas tunnel and authenticated proxy (`8189`), invalidating active canvas sessions |
| GET | `/api/v1/comfyui/canvas/url` | Return the authenticated HTTPS `/_colabone_auth?token=<token>` launch URL on demand (omitted from snapshots and logs) |
| GET | `/api/v1/comfyui/tts-engines` | List the 8 declared remote flagship TTS engines (`catalog/comfyui.json`), capabilities, VRAM/license metadata, 10 built-in Chinese voices, and 9 official Qwen3-TTS CustomVoice speakers |
| POST | `/api/v1/comfyui/tts-preview` | Return a cached remote GPU short-prose voice audition WAV (`cached: true`; omits inline `data` when `size > 512 KiB` for chunked retrieval) or queue an async cancellable `comfyui_tts_preview` task (`cached: false`, HTTP `200`) via isolated remote TTS worker subprocesses (`server/tts_engines.py` and `server/tts_worker_*.py`) with VRAM/disk preflight before unloading active engines |
| GET | `/api/v1/comfyui/tts-previews/{preview_id}` | Fetch a cached remote WAV audition record (`cached: true`, `preview_id`, `engine_id`, `voice_preset`, `text`, `duration_seconds`, `sample_rate`, `size`, `sha256`, `mime`, base64 `data`; chunked reads also return `offset`, `chunk_size`, and `has_more`) by 32-hex `preview_id`, with optional bounded chunk parameters `?offset=...&length=...` (`length <= 512 KiB`). Status codes: `200`, `400` (malformed `preview_id` or `offset >= size`), `401` (missing/invalid Bearer token), `404` (missing/corrupted cached preview), `409` (quiescing/releasing), `422` (invalid query bounds) |
| GET | `/api/v1/comfyui/workflows` | List built-in pack templates (`catalog/comfyui.json`) and custom imported workflows stored in `/content/colabone-data/workflows/**` |
| POST | `/api/v1/comfyui/workflows` | Validate and import a ComfyUI API-format JSON workflow (`WorkflowImportRequest`: max 2 MiB, max 500 nodes; rejects canvas-format graphs with top-level `nodes`), auto-extract up to 32 typed form fields (`WorkflowField`), and sync to `ColabOne_Drive/workspace/workflows/**` |
| DELETE | `/api/v1/comfyui/workflows/{workflow_id}` | Delete a custom workflow and move its remote Drive file to `workflows/.trash/` |
| POST | `/api/v1/comfyui/inputs` | Upload validated input media (`filename` + base64 `data`) for `image`/`audio` fields (extensions `png/jpg/jpeg/webp/wav/mp3/flac/ogg/m4a`; max 16 MiB image, max 64 MiB audio); returns a 32-hex asset ID |
| POST | `/api/v1/comfyui/run` | Submit `WorkflowRunRequest` (`workflow_id`, up to 128 `{node_id}.{input_name}` scalar `overrides`, up to 32 uploaded media `inputs`); launches a cancellable remote task executing over ComfyUI's loopback HTTP/WebSocket API |
| GET | `/api/v1/comfyui/outputs/{output_id}/asset` | Bounded base64 binary chunk read (`offset`, `length` <= 512 KiB) returning `data`, `size`, `offset`, `sha256`, `extension`, `mime`, and `filename` for SHA-256-verified preview and native export |
| POST | `/api/v1/comfyui/outputs/{output_id}/export-drive` | Copy a verified remote output directly to `My Drive / ColabOne_Drive/outputs` when Drive is connected |
| DELETE | `/api/v1/comfyui/outputs/{output_id}` | Delete an output artifact and move its Drive files to `comfyui-outputs/.trash/` |

### Short Drama Studio

The desktop keeps the editable shot list, photos and rehearsal clips in its own local project library. Saving a video in Colab does not register a new project. Use **Open Project** for a portable `*.colabone.json` file. A local producer can also place a completed file in the desktop configuration directory's `drama-inbox` folder. On Windows the default is `%LOCALAPPDATA%\ColabOne\drama-inbox`. Use an atomic rename after writing. The desktop checks each file when the host opens the studio, verifies its photos and rehearsal clips, and saves the project and import receipt together. It preserves existing project IDs and edits. Deleting a project does not trigger another automatic import of the same file. Exported video links resolve only when the associated videos are present in the local output library.

For `workflow_id=short-drama-h3`, send the episode as JSON text in `overrides["pipeline.episode_json"]`. Start with `quality="draft"` and review the 480P cut. Preserve the project ID, shot plan, takes, seeds and ordered reference bytes across passes. Sampling a new final take requires its matching draft in the current Colab runtime cache. Set `reuse_draft_audio=true` to keep the approved soundtrack. This also requires the matching per-shot drafts. The service reports missing takes before starting the render.

### Speech in a shot

With `comfyui_short_drama_narration`, set `delivery` on each item in `dialogues`. Keep the spoken text and its punctuation in `text_primary`. Use `emotion_prompt` to direct the performance. H3 samples the picture and speech together. An initial draft requires no voice enrollment, voice file or separate speech service.

With `comfyui_short_drama_readings`, a Chinese line can include up to 32 optional pronunciation hints. For example, use `"readings":[{"index":1,"char":"行","pinyin":"xing2"}]` for `横行`. Count Unicode code points from zero after trimming the line. Each index must match the original character and occur once. The service checks the syllable and tone against `COLABONE_DRAMA_READINGS`. Only H3 receives the phonetic spelling. Subtitles and alignment keep the original script. Listen to the new take to confirm the pronunciation.

| Delivery | Speaker | On-screen behavior |
| --- | --- | --- |
| `dialogue` (default) | Character name or alias | The speaker articulates the line unless the shot is off screen. |
| `narration` | Omit or use `Narrator` | The unseen narrator stays outside the cast. |
| `inner` | Character name or alias | The character thinks the line without moving their lips. |

Use the same alias as the character references for visible speakers. Lines play in array order, including lines over an empty setting. Allow time for every line, including the reaction. Review the actual audio for speech timing, words and speaker assignment. Forced alignment places captions against the supplied text and cannot validate a performance.

Caption display and export retain only internal commas as punctuation. The script and H3 input keep the original punctuation. Vertical captions use larger bold text, with wrapping adjusted to fit the video width.

### Continuing a shot

Runtimes advertising `comfyui_short_drama_continuation` accept `continue_previous: true` on a shot or reaction that continues the preceding camera setup. Both shots must show the same cast with picture references in the same scene. Omit `start_keyframe` and use at most eight other pictures. Use a separate opening frame for a change of angle, a cutaway or a scene change.

The runtime takes the last frame of the preceding clean, edited clip and uses it as picture 1 and the frame-zero guide. The frame stays on the Colab runtime. Retaking an upstream shot invalidates its dependent clips until the next independent shot. This works with drafts, native finals and Colab super-resolution. Paid regeneration rejects automatic continuation.

### Optional motion reference

The studio accepts a local MP4 or WebM rehearsal between 0.5 and 15 seconds, up to 12 MiB, with the shot's aspect ratio. The original clip stays in the project, including exported copies. Previewing and editing review timestamps require no GPU. When the operator enables motion for a shot, the client sends only the sampled pictures. Changing the blocking, camera, cast or shot length requires the operator to confirm the clip again.

For runtimes advertising `comfyui_short_drama_motion`, non-card shots of 2 to 14 seconds may include `motion_sheets`. This ordered list uses existing `input:` or `input_id:` references and is separate from the nine picture slots. Each image contains 36 frames in a 6 by 6 grid, left to right then top to bottom. Portrait cells are 320 by 576 pixels. Landscape cells are 576 by 320. Sample the whole clip including both endpoints at the smallest frame count of the form `17k + 5` covering `24 * duration_seconds`. Pad unused cells in the last sheet with black. A five-second shot uses four sheets for 124 frames. The runtime reconstructs one silent 24 fps video for Ref2VA and trims padding before inference. The edit keeps the requested duration.

Motion works with drafts, native final cuts and Colab super-resolution. Paid regeneration does not support a separate motion reference. For a controlled comparison, keep the approved direction, images, take and seed fixed and toggle motion on the same shot. A review interval changes the nine sampling times without invalidating a rendered take.

#### Storyboard rehearsal on desktop

The native studio asks the configured text provider to decide which shots need rehearsal. The `short_drama.create` mode `choreography` takes the storyboard text, cast descriptions, framing and timing. A skip contains `needed: false` and a `reason`. Otherwise the response includes `movement`, `camera`, `beat`, integer `start` and `end` percentages, and a `script` of Python expression lines. The writer receives no preset list. A requested revision can include `previous`, `revision` and `force: true`. The old `blocking` command remains available. Without a writer, local presets are available. Automatic staging preserves manual references and skips locked shots, title cards, cutaways and offscreen shots. It supports 2 to 14 seconds with one to four visible performers.

Install Blender separately on the desktop. The client searches standard locations and PATH, or accepts an absolute executable path in `COLABONE_BLENDER_PATH` at startup. The native bridge runs a trusted renderer in background Blender with its bundled interpreter. Only the main desktop window can request local rendering. A rehearsal uses no Colab GPU or cast photos.

#### Editing the per-shot script

Each frame evaluates expressions at `t` in seconds with `duration`, `start`, `end` in seconds and `pi`. Script coordinates are metres in world space, positive X right, positive Z up, with the camera normally on the negative Y side. Angles are degrees except inputs to trigonometric functions. Use one assignment or drawing call per line. Scalars and three-component tuples support arithmetic and indexing. Helpers include `mix(a,b,u)`, `ease(t,begin,finish)`, `clamp`, `min`, `max`, `sin`, `cos`, `abs` and `sqrt`. For example, this one-performer shot combines a curved lateral move, a change of elevation and a focus on a rising prop.

```python
u = ease(t, start, end)
hand = mix((0.27,-0.2,1.0), (0.43,-0.2,1.42), u)
actor(1, (0,0,0), 0, right=hand, nod=10-16*u)
ball("prop", hand+(0,0,0.082), (0.12,0.12,0.12), (0.6,0.12,0.03))
camera((0.35*sin(pi*u), -4+u, 0.9+0.6*u), (0.18,0,1+0.2*u), 45+3*u)
```

Use one `actor(index, root, yaw)` per numbered performer. Optional keywords are `right`, `left` (palm centres), `right_foot`, `left_foot` (heel contact points), `lean`, `nod`, `turn`, `twist`, `crouch` (metres) `right_grip`, `left_grip` (wrist angle) and `right_curl`, `left_curl` (finger flexion, 0 open, 1 closed, automatic if omitted). Use `box` and `ball` with a unique name, centre, full dimensions, constant RGB tuple and optional XYZ rotation. A `rod` takes a name, two endpoints, diameter and RGB. The single `camera(eye, target, lens, roll)` uses a vertical 32 mm sensor and optional roll. Scripted shots can vary the lens, target, position and roll independently.

For a contact beat, add up to 24 fixed checks to the script. For example, `touch(1,"right","gift",start)` and `touch(2,"left","gift",start)` check both performers at a shared handoff. Use `touch(1,"right",2,"left",end)` for direct contact between two hands. Side names are anatomical. Times accept seconds or fixed expressions using `start`, `end` and `duration`. The check uses the closest rendered frame and requires a palm or finger within 5 mm of the named surface. A forearm alone cannot satisfy it. Check multiple instants to verify a sustained hold.

Use `screen("rim","can","right",0,duration)` when the spout must point to the viewer's right throughout the shot. The first prop must project to the specified side of the second prop. Each script accepts up to 24 checks using `left`, `right`, `above` or `below`. Omit the last time to check one frame. Times use the same syntax as `touch` and intervals include both endpoints. The renderer checks both centres (midpoints for rods) against the frame boundaries, including camera roll, and requires at least 0.05 mm of separation on the 32 mm vertical film plane along the selected axis. Use the interval where both parts must be in frame. Review occlusion and the finished H3 shot separately.

The desktop examines the posed meshes frame by frame before rendering. It rejects hand intersections, including enclosed fingers, with a small allowance for surface contact and intentional joint overlap. Failed checks identify a frame and performer. The desktop retains old rehearsals for comparison and requires a fresh render of older unarticulated characters. Replacing a start frame, end frame or predecessor requires renewed approval. The inspector uses the same picture sizes and sampling times as the motion sheets. These checks apply to local geometry. Review the actual H3 take separately for finger count, hand ownership, grip, prop continuity and cuts. Occluded fingers alone are insufficient evidence of a defect.

Blender interprets a bounded subset of the Python syntax tree. Model text remains data in the shot plan. The interpreter accepts no attribute access, imports, file operations, loops or calls outside the listed API. It validates the whole timeline before animating. Limits include 16,000 UTF-8 bytes, 256 lines, 3,200 syntax nodes and 32 props. A fresh script rejected by the interpreter may receive one automatic text correction. Manual edits and imported scripts require explicit revision to send them back to the writer.

Review the silent clip and adjust its script or request a rewrite. Rendering always resets approval. Shot or script changes require a fresh preview and confirmation. Skipping the reference lets the shot proceed without motion input. H3 receives the selected video frames only, never the script. Sampling time edits only affect review.

### Delivery options

| Episode quality | Delivery | Result |
| --- | --- | --- |
| `draft` | omit | 480P review cut |
| `final` | omit | 768P H3-Base render |
| `final` | `sr1080` | 768P edit, then 2× SPAN super-resolution and a 1080P center crop on Colab |
| `final` | `h3_1080` | Paid MiniMax 2K regeneration of each native audiovisual take, then a 1080P edit |

Both 1080P paths require the runtime capability `comfyui_short_drama_1080p` and deliver 24 fps video at 1920 × 1080 or 1080 × 1920 with stereo AAC. Title cards are rendered directly. Only the paid path sends source video, direction and reference media to MiniMax. It requires the desktop owner's explicit approval for each submission. The single-use grant is tied to the episode, inputs and runtime. Keep keys and grants out of project files. If a submission times out before MiniMax returns a task ID, check the provider's task history before retrying. For a known task ID, retrying the same take on the same runtime resumes polling.

#### Automatic score and dialogue mix

When the runtime advertises `comfyui_short_drama_score`, the studio and `colabOneDramaPayload` include a `score` object for whole-film drafts and finals. The default is `auto`. The director chooses cues from the story, performance and dialogue. Older projects can use the studio's local cue planner. Use passes `audition` and `trial` for dry screen tests. Subtitle-only changes retain the selected take's mix.

When submitting raw JSON, always set `score.mode` explicitly. Legacy requests that omit `score` keep the original track without loading the music model. Multi-shot requests without a score produce a warning and their outputs report `score_mode` as `off`.

```json
{
  "score": {
    "mode": "auto",
    "cues": [
      {"start": 1, "mood": "tender", "intensity": 2, "brief": "light felt piano"},
      {"start": 3, "mood": "suspense", "intensity": 4},
      {"start": 6, "mood": "silence", "intensity": 1}
    ]
  }
}
```

Each cue starts on a one-based shot number and lasts until the next cue or the end of the edit. Start at shot 1 and use strictly increasing shot numbers. Intensity ranges from 1 to 5. Moods are `tender`, `suspense`, `action`, `relief`, `playful`, `somber`, `wonder`, `neutral` and `silence`. At least one cue must contain music. The optional `brief` holds up to 200 characters of instrumental direction. Use `{"mode":"off"}` without cues for a dry export.

The first uncached score loads the existing ACE-Step 1.5 Turbo checkpoint on Colab (about 10 GB). The runtime reuses themes by project and musical direction across picture passes. It mixes after assembly, using speech-band activity in scripted dialogue and voice-over shots to lower music by up to 10 dB. Music never enters the dry shot cache or H3 guide audio.

Set `score.remix_only` to `true` with either mode to create another mix of a cached draft or Colab final. Keep the original visual inputs, delivery and `reuse_draft_audio` setting. Missing takes stop the request before rendering. This option cannot invoke H3, upscaling or paid regeneration. If scoring fails, cached shots remain available for a retry or a dry export.

### Remote TTS voice audition endpoints & Go controller commands

All TTS audition routes require the per-runtime control Bearer token on `127.0.0.1:7860` and execute exclusively on the remote Colab GPU.

#### `POST /api/v1/comfyui/tts-preview`

Resolves a deterministic 32-hex `preview_id` (from `engine_id`, `voice_preset`, `preview_text`, `voice_prompt`, `emotion_prompt`, `ref_text`, and SHA-256 digests of any uploaded reference audio inputs) across all 8 flagship TTS engines (`catalog/comfyui.json`), supporting the **10 curated built-in Chinese female & male voices**, the **9 official Qwen3-TTS CustomVoice native speakers**, custom Voice Design / emotion prompts, and uploaded voice/emotion reference audio.

Request JSON shape (`ComfyTtsPreviewRequest` / `ColabOneComfyTtsPreviewRequest`, unknown fields forbidden):

```json
{
  "engine_id": "voxcpm2",
  "voice_preset": "shen_zhiyi",
  "preview_text": "",
  "voice_prompt": "",
  "emotion_prompt": "",
  "ref_audio_input_id": "",
  "ref_text": "",
  "emotion_ref_input_id": "",
  "hf_token": ""
}
```

- `engine_id` (required): Safe engine ID (`^[a-zA-Z0-9_-]{1,80}$`) declared in `catalog/comfyui.json`.
- `voice_preset` (optional): Built-in Chinese voice preset ID or official Qwen3-TTS CustomVoice speaker preset ID (`^[a-zA-Z0-9_-]{1,64}$`); defaults to the engine's default preset when blank. Official Qwen3-TTS CustomVoice speakers are addressed via their `qwen_*` preset IDs (`qwen_vivian`, `qwen_serena`, `qwen_uncle_fu`, `qwen_dylan`, `qwen_eric`, `qwen_ryan`, `qwen_aiden`, `qwen_ono_anna`, `qwen_sohee`).
- `preview_text` (optional, max 600 chars): Custom audition text; when blank, automatically resolves to the tailored short prose passage paired with the selected voice/speaker.
- `voice_prompt` (optional, max 600 chars) & `emotion_prompt` (optional, max 240 chars): Optional Voice Design / emotion style direction overrides.
- `ref_audio_input_id` / `emotion_ref_input_id` (optional, 32-hex asset IDs from `POST /api/v1/comfyui/inputs`) & `ref_text` (optional, max 600 chars): Reference audio and transcript for voice cloning or disentangled emotion reference (e.g., `IndexTTS-2.5`).
- `hf_token` (optional, omitted when empty, redacted from logs and snapshots): Transient Hugging Face token for gated upstream weights, automatically injected from `vault.enc` by the Go desktop controller when saved.

Response JSON shape — **cache hit (`200 OK`, `cached: true`)**:

```json
{
  "cached": true,
  "preview_id": "a1b2c3d4e5f60718293a4b5c6d7e8f90",
  "engine_id": "voxcpm2",
  "voice_preset": "shen_zhiyi",
  "text": "……",
  "duration_seconds": 4.0,
  "sample_rate": 48000,
  "size": 384044,
  "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "mime": "audio/wav",
  "data": "<base64-encoded WAV>"
}
```

When a cached preview WAV is larger than `512 KiB` (`524,288` bytes), `POST /api/v1/comfyui/tts-preview` (and the `comfyui.tts.preview` desktop command) returns the metadata-only `cached: true` payload (omitting inline `data` while returning `size` and `sha256`). The desktop frontend then invokes `comfyui.tts.preview.asset`, which retrieves and reassembles the WAV in bounded `<= 512 KiB` chunks via `GET /api/v1/comfyui/tts-previews/{preview_id}?offset=...&length=...` and verifies size and SHA-256.

Response JSON shape — **cache miss (`200 OK`, async synthesis task queued)**:

```json
{
  "cached": false,
  "preview_id": "a1b2c3d4e5f60718293a4b5c6d7e8f90",
  "engine_id": "voxcpm2",
  "voice_preset": "shen_zhiyi",
  "text": "……",
  "sample_rate": 48000,
  "task": {
    "id": "f0e1d2c3b4a5968778695a4b3c2d1e0f",
    "kind": "comfyui_tts_preview",
    "model_id": "voxcpm2",
    "state": "running",
    "progress": 0.05,
    "message": "正在合成音色试听音频（voxcpm2）"
  }
}
```

On a cache miss, `POST /api/v1/comfyui/tts-preview` always returns HTTP `200` with the queued background `task`. The worker task runs VRAM and disk preflight first (before disturbing resident workloads), then unloads any loaded `llama-server` model and calls ComfyUI `/free` to reclaim GPU VRAM, executes an isolated remote TTS worker subprocess (`server/tts_engines.py` and `server/tts_worker_*.py`) while pausing the idle auto-release countdown, caches the mastered WAV under `preview_id`, and supports cooperative cancellation via `DELETE /api/v1/tasks/{id}`. Preflight failures or worker runtime errors surface asynchronously via `task.state == "failed"` and `task.error` (not HTTP `502`). Status codes: `200` on cache hit or queued background task submission, `400` / `422` on invalid engine/preset/asset IDs or validation failure, `401` on invalid Bearer token, `409` when another remote task owns the GPU or the instance is releasing.

#### `GET /api/v1/comfyui/tts-previews/{preview_id}`

Fetches a cached remote WAV audition asset by its 32-hex `preview_id` (used both after a `comfyui_tts_preview` task reaches `completed` and whenever an oversized `> 512 KiB` cache hit omits inline `data`). Touches runtime activity and supports optional bounded chunked reads via `?offset=<byte>&length=<bytes>` (`length <= 512 KiB`), returning the cached preview JSON (`cached: true`, `preview_id`, `engine_id`, `voice_preset`, `text`, `duration_seconds`, `sample_rate`, `size`, `sha256`, `mime`, base64-encoded WAV `data`, plus `offset`, `chunk_size`, and `has_more` for chunked reads). Status codes: `200` on success, `400` on malformed `preview_id` or out-of-bounds `offset >= size`, `401` on missing/invalid Bearer token, `404` on missing/corrupted cached preview, `409` when the instance is quiescing/releasing, and `422` on invalid query parameter bounds (such as `offset < 0` or `length > 524288`).

#### Go controller desktop commands (`ColabOneDesktop.Command`)

- **`comfyui.tts.preview`**:
  - Validates the request strictly via `comfyui.ValidateTtsPreviewRequest` (`ColabOneComfyTtsPreviewRequest`, forbidding unknown fields and nulls), automatically attaches the saved Hugging Face token from local `vault.enc` when not explicitly passed (redacted in all logs and snapshots), proxies `POST /api/v1/comfyui/tts-preview` (120 s RPC timeout), triggers a remote state refresh when `cached` is `false`, and returns the JSON payload above. On an oversized (`> 512 KiB`) cache hit, it returns the metadata-only `cached: true` payload (omitting inline `data`), and the desktop frontend then invokes `comfyui.tts.preview.asset` to retrieve the audio.
  - Example payload: `{ "engine_id": "qwen3_tts", "voice_preset": "qwen_vivian", "preview_text": "" }` (official Qwen3-TTS CustomVoice speakers use their `qwen_*` preset IDs: `qwen_vivian`, `qwen_serena`, `qwen_uncle_fu`, `qwen_dylan`, `qwen_eric`, `qwen_ryan`, `qwen_aiden`, `qwen_ono_anna`, `qwen_sohee`).
- **`comfyui.tts.preview.asset`**:
  - Accepts `preview_id` (or alias `id`), validates strict 32-hex format, retrieves and reassembles the cached WAV in bounded `<= 512 KiB` chunks via `GET /api/v1/comfyui/tts-previews/{preview_id}?offset=...&length=...` (60 s RPC timeout per request), verifies size and SHA-256, and returns the reassembled cached WAV preview JSON so the desktop frontend (`verifyAndDecodeColabOneBase64AudioUrl`) can verify `sha256` in memory before creating an object URL and playing the audition clip locally.
  - Example payload: `{ "preview_id": "a1b2c3d4e5f60718293a4b5c6d7e8f90" }`.

Manifests and validation (`common/comfyui.py` and `catalog/comfyui.json`):
- `catalog/comfyui.json` (`ComfyCatalog`) pins ComfyUI `repo`, `tag` (`v0.50.0`), `commit` (`908b255d84823bcd8449ce149bdd1ef3706a6490`), `port` (`8188`), `proxy_port` (`8189`), `tts_engines` (the 8 flagship remote GPU TTS engines with pinned repos/revisions, VRAM/disk thresholds, upstream license metadata, and voice presets), and an extensible `templates` list of `WorkflowTemplate` packs (including built-in digital-human long-video pipelines whose default TTS engine is `"fish_drama3"`, fashion try-on, and 2D anime/manga drama studio).
- `WorkflowTemplate` declaratively lists pinned `custom_nodes` (`ComfyNodeSpec` with 40-char commit SHA), validated `pip_packages`, and pinned `models` (`ComfyModelRef` with 40-char Hugging Face revision, 64-char SHA-256, and allowlisted ComfyUI `target_dir`: `checkpoints`, `diffusion_models`, `loras`, `vae`, `text_encoders`, `clip_vision`, `wav2vec2`, `controlnet`, `upscale_models`, `audio_encoders`).
- Auto-extracted `WorkflowField` entries support `text`, `textarea`, `number`, `integer`, `boolean`, `select`, `image`, and `audio`.
- Output media allowlist (`ALLOWED_OUTPUT_MIME`): `image` (`png`, `jpg`, `jpeg`, `webp`, `gif`), `video` (`mp4`, `webm`), and `audio` (`wav`, `mp3`, `flac`), up to 512 MiB per file. Desktop preview (`frontend/src/comfyui.ts`) blocks active or scriptable MIME types (`image/svg+xml`, HTML, JS) and verifies SHA-256 in memory before creating an object URL (including `verifyAndDecodeColabOneBase64AudioUrl` for TTS audition WAVs); native `ExportWorkflowOutput(id)` verifies SHA-256 and atomically writes to the user-selected save path.

Desktop commands (`ColabOneDesktop.Command`) for ComfyUI:
- Engine: `comfyui.start`, `comfyui.free`, `comfyui.stop`
- Workflow Studio: `comfyui.workflow.import`, `comfyui.workflow.delete`, `comfyui.input.upload`, `comfyui.run` (cancellable via `task.cancel`)
- TTS Voice Audition: `comfyui.tts.preview` (cached remote GPU voice audition synthesis / async `comfyui_tts_preview` task), `comfyui.tts.preview.asset` (cached SHA-256-verified WAV preview fetch)
- Outputs: `comfyui.output.asset` (chunked verified read used by preview and `ExportWorkflowOutput`), `comfyui.output.export_drive`, `comfyui.output.delete`
- Native Canvas: `comfyui.canvas.start`, `comfyui.canvas.stop`, `comfyui.canvas.url` (used by `ColabOneDesktop.OpenComfyCanvas("window" | "browser")` in `console/comfyui.go` and explicit link copy; session tokens and tunnel tokens never appear in desktop snapshots or logs).
