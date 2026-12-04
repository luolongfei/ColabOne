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
