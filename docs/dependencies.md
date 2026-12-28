# Dependency refresh, 2026-12-28

Versions were checked against the official Go downloads feed, Go module proxy, npm/PyPI registries, and upstream GitHub releases and default branches. MyGo and its runtime were upgraded from `v0.11.1` to the latest release `v1.0.0-beta.17` (tagged `latest` on npm and GitHub), with the native splash screen (`console/splash.go`) migrated to MyGo 1.0's retained `ui` and `style` API and verified with `go tool mygo vet`. Go was upgraded to `1.28rc1` (supported natively by `actions/setup-go@v7` via `go-version-file: console/go.mod`). TypeScript remains `~6.0.3` because `vue-tsc` `3.4.5` depends on `@volar/typescript` `2.5.0-alpha.3` whose peer range is still `<7`.

## Updated components (2026-12-28)

| Component | Previous | Selected |
| --- | --- | --- |
| Go | 1.27.5 | 1.28rc1 |
| MyGo (`github.com/egoist/mygo` / `mygo-runtime`) | v0.11.1 / 0.11.1 | v1.0.0-beta.17 / 1.0.0-beta.17 |
| coder/websocket | v1.8.16 | v1.8.17 |
| Node.js local toolchain (26 LTS line) | v26.14.0 | v26.15.1 |
| Vue | 3.5.47 | 3.5.48 |
| Vite | 8.4.4 | 8.4.6 |
| Vite Vue plugin (`@vitejs/plugin-vue`) | 6.1.1 | 6.1.2 |
| vue-tsc | 3.4.2 | 3.4.5 |
| Playwright (`@playwright/test`) | 1.66.0 | 1.66.1 |
| Shiki (`@shikijs/*`) | 4.6.1 | 4.8.2 |
| Three.js (`three` / `@types/three`) | 0.187.0 | 0.188.0 |
| flag-icons | 7.9.0 | 7.10.0 |
| FastAPI | 0.168.1 | 0.169.1 |
| Starlette / annotated-types / opentelemetry-api | 1.10.0 / 0.8.0 / 1.46.1 | 1.11.2 / 0.9.0 / 1.46.2 |
| llama.cpp, Ubuntu CUDA 12.8 | b13409 | b13747 |
| Seppia, Linux CUDA 12.8 | v0.7.0 | v0.8.6 |
| Strata (control + q4_lite + qwen38 + inkling2) | v0.2.33 (0.1.83) | v0.2.44 (control 0.1.96; q4_lite & qwen38 v0.2.42/0.1.94; inkling2 v0.2.33/0.1.83) |
| SGLang | 1.0.0 | 1.0.1 |
| cloudflared | 2026.12.1 | 2026.12.2 |
| ComfyUI | v0.49.0 | v0.50.0 |

Remote source commits were reviewed and advanced for `GVCLab/PersonaLive` (`e82e4eeb1160`), `facebookresearch/sam3` (`8a0d491a3db5`), and `nomadkaraoke/python-audio-separator` (`f5aa3fd4bcc4`, v0.49.2). `niehen6174/sglang` stays pinned to `5a39075c97b65fb645a51940eac631ed64fe328c` (`niehen/vidu-s3-day0`), and all other pinned repositories already match their upstream default branch heads. Strata's shape engine URLs follow Strata `v0.2.44`'s official `strata-feed.json`, since unchanged shape engines are served from the latest release that rebuilt them. All remote binary SHA-256 digests were verified against upstream release assets and `SHA256SUMS.txt`, and `server/requirements.txt` was regenerated with `uv pip compile --generate-hashes --upgrade`.

---

# Dependency refresh, 2026-12-16

Versions were checked against the official npm/PyPI registries, Go module proxy, and upstream GitHub releases. Stable releases are used where available (llama.cpp uses official `b13409`, newer than `v1.2.0`; MyGo remains on stable `v0.11.1` rather than `v1.0.0-beta.13`; TypeScript remains `~6.0.3` because `vue-tsc` 3.4.2 depends on `@volar/typescript` 2.4.33 whose peer range is `<7`).

## Updated components (2026-12-16)

| Component | Previous | Selected |
| --- | --- | --- |
| Go | 1.27.4 | 1.27.5 |
| coder/websocket | v1.8.15 | v1.8.16 |
| golang.org/x/crypto | v0.59.0 | v0.62.0 |
| golang.org/x/image | v0.48.0 | v0.49.0 |
| golang.org/x/sys | v0.50.0 | v0.51.0 |
| golang.org/x/net / x/text / klauspost/compress | v0.63.0 / v0.44.0 / v1.20.5 | v0.65.0 / v0.45.0 / v1.21.0 |
| Vite | 8.4.1 | 8.4.4 |
| vue-tsc | 3.3.14 | 3.4.2 |
| Playwright | 1.65.2 | 1.66.0 |
| Shiki (`@shikijs/*`) | 4.6.0 | 4.6.1 |
| flag-icons | 7.6.0 | 7.9.0 |
| Prettier | 3.10.2 | 3.10.3 |
| FastAPI | 0.165.1 | 0.168.1 |
| Uvicorn | 0.55.0 | 0.58.0 |
| pip (dev) | 26.3 | 26.3.1 |
| llama.cpp, Ubuntu CUDA 12.8 | b13132 | b13409 |
| Seppia, Linux CUDA 12.8 | v0.6.4 | v0.7.0 |
| Strata (control + q4_lite + qwen38 + inkling2) | v0.2.29 / v0.2.25 | v0.2.33 (0.1.83) |
| cloudflared | 2026.12.0 | 2026.12.1 |
| rclone | v1.76.0 | v1.76.1 |
| ComfyUI | v0.47.0 | v0.49.0 |
| Google Colab CLI (local `.venv` + Go protocol parity) | 0.7.5 | 0.8.1 (main `8ba63ff`) |
| actions/cache | v5 | v6 |

Remote source commits were reviewed and advanced for `ComfyUI-KJNodes`, `ComfyUI-VideoHelperSuite`, `SoulX-FlashHead`, `MuseTalk`, `python-audio-separator`, and `sam3`. `niehen6174/sglang` stays pinned to `niehen/vidu-s3-day0` (`5a39075c97b65fb645a51940eac631ed64fe328c`), and all other pinned repositories already match their upstream default branch heads. Official SHA-256 digests were verified for all remote engine and tool binaries, and `server/requirements.txt` was regenerated with `uv pip compile --generate-hashes --upgrade`.

Colab tunnel client compatibility was also synchronized with upstream `google-colab-cli` (`#316` minimal `{}` JSON body on body-less POST requests to avoid HTTP 411, and `#345` single-shape allowlist in `ResolveAssignShape` so `G4` and `H100` omit `shape=hm`), along with actionable fast-503 diagnostics in the GPU allocator.

---

# Dependency refresh, 2026-12-04

Versions were checked against the official npm/PyPI registries, Go module proxy, and upstream GitHub releases. Stable releases are used where available. llama.cpp uses the official `b12977` development build because the stable `v1.1.0` predates Qwen4 tokenizer support.

## Updated components

| Component | Previous | Selected |
| --- | --- | --- |
| llama.cpp, Ubuntu CUDA 12.8 | b12032 | b12977 |
| MyGo / mygo-runtime | 0.10.0 | 0.11.1 |
| Go | 1.27.3 | 1.27.4 |
| Node.js build and CI line | 24 | 26 LTS |
| Vue | 3.5.46 | 3.5.47 |
| Vite | 8.3.8 | 8.4.1 |
| Vite Vue plugin | 6.0.11 | 6.1.1 |
| Vitest | 5.1.1 | 5.1.2 |
| Playwright | 1.65.1 | 1.65.2 |
| Prettier | 3.10.1 | 3.10.2 |
| FastAPI | 0.165.0 | 0.165.1 |
| Uvicorn | 0.54.0 | 0.55.0 |
| HTTPX | 0.28.1 | 0.29.0 |
| cloudflared | 2026.11.0 | 2026.12.0 |
| Sarasa UI SC | 1.0.43 | 1.0.44 |
| actions/setup-node | v6 | v7 |

Go and npm dependency graphs were refreshed, and the remote Python hash lock was regenerated with `uv pip compile --upgrade`. Official release SHA-256 digests remain pinned for remote binaries. Font assets were rebuilt from the verified upstream archive. Copyright and license notices remain in `NOTICE` and `third_party/`.

Remote source pins were advanced for MOSS-TTS, KJNodes, VideoHelperSuite, SeedVR2 and SageAttention. Their upstream changes were reviewed before updating. SageAttention includes fixes to CUDA stream/device handling, Blackwell SM counts, int64 indexing and `smooth_k` forwarding. The other pinned source repositories were checked and already match their upstream default branch heads. ComfyUI `v0.47.0` and rclone `v1.76.0` are already the latest stable releases.

## Compatibility boundaries

These are deliberate exceptions to selecting the highest version number:

- TypeScript remains `~6.0.3`. The latest `vue-tsc` 3.3.14 depends on `@volar/typescript` 2.4.30, whose peer range is `<7`. Installing TypeScript 7.0.2 produces incompatible peer dependencies. Vue type checking must remain enabled.
- MOSS-TTS retains Transformers 5.0.0, matching its upstream `torch-runtime` extra. Ming-3.0-TTS retains Transformers 4.46.3 and the compatible Tokenizers 0.20 line, matching its upstream model API requirements.
- VoxCPM retains Transformers `<5` because its tokenizer path depends on `LlamaTokenizerFast`. LongCat, SeedVR2, FlashVSR and Foley retain their existing Transformers, Diffusers and Hugging Face Hub compatibility bounds. Removing these bounds requires separate model-output validation and cannot be inferred from control-service unit tests.
- Python 3.12 remains the remote-service compatibility baseline. Colab supplies Python, CUDA, PyTorch, TorchVision, TorchAudio, Triton and GPU drivers; the application preserves their matched ABI instead of independently replacing them with PyPI's newest versions.
- Model weights and their content hashes are model assets, not application libraries. This refresh does not replace the user's downloaded models or change model identities. Static third-party brand artwork keeps its existing attribution.
- Optional dependencies appearing only in upstream Go module graphs are not forced into the application when `go mod tidy` excludes them. Runtime and build-tool dependencies used by ColabOne are updated.

Sources: [MyGo 0.11.1](https://github.com/egoist/mygo/releases/tag/v0.11.1), [Qwen4 support](https://github.com/ggml-org/llama.cpp/pull/33626), [llama.cpp b12977](https://github.com/ggml-org/llama.cpp/releases/tag/b12977), [MOSS-TTS dependency specification](https://github.com/OpenMOSS/MOSS-TTS/blob/6d24d68d3cb785c9ce8b627e18e1ae83c162c7f0/pyproject.toml), [Ming-3.0-TTS requirements](https://github.com/inclusionAI/Ming-3.0-tts/blob/c88c023ea6ccc08fd1e7a1d289cb6246c21deff1/requirements.txt).

## Qwen4 correction and validation scope

The original failure was `unknown pre-tokenizer type: 'qwen4'`. Build b12977 includes the upstream vocabulary fix. A local smoke check against the official CPU binary loaded a synthetic GGUF with `tokenizer.ggml.pre=qwen4` and tokenized an unmerged token successfully. This exercises the actual tokenizer without model weights or paid GPU use.

Loader diagnostics now preserve the underlying cause across auto-fit wrappers and cleanup messages, deduplicate repeated causes, and stop retrying definitive tokenizer/architecture/file-format failures. Memory and KV-cache failures remain eligible for the existing fallback plans. Regression tests cover both paths with the original failure sequence.

Browser regression testing also exposed a Vite 8.4 CSS preload behavior change. The 3D workbench loader now allows recognized stylesheet failures to continue module loading, then waits for its same-origin stylesheet repair before opening the workbench. JavaScript import failures still use the existing retry and stale-resource diagnostics.

Full offline validation uses `python tools/install.py --root <temporary directory> --check --with-e2e`, including cross-platform Go vet, Go/Python/frontend tests, embedded-service equality checks, TypeScript build, native self-test and browser E2E. A passing offline run does not certify every third-party GPU model or replace native macOS and paid GPU acceptance.

The final full check passed on 2026-12-04: 711 Python tests plus 15 subtests, 816 frontend tests, 127 Playwright scenarios, Go tests on Linux, and Go vet targeting Linux/Windows/macOS. `npm audit` reported no known vulnerabilities. The Windows app was rebuilt, passed its native self-test, restarted, and its window was inspected. The installed executable matches the build's SHA-256 and reports Go 1.27.4 / MyGo 0.11.1. The real Qwen4 GPU load and generation remain pending budgeted acceptance; the active desktop was allocating a replacement G4 runtime at the final inspection.
