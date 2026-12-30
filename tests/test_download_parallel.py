import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
import pytest
from server.download import (
    ColabOneTransfer,
    parallel_file,
    metadata_path,
    cached_bytes,
    ColabOneRangeUnsupportedError,
)
from server.runtime import ColabOneTask, ColabOneCancelledError


@pytest.fixture
def source():
    payload = bytes(range(256)) * 128
    state = {
        "active": 0,
        "peak": 0,
        "ranges": [],
        "fail_once": False,
        "ignore": False,
        "bad_range": False,
        "hold_after": None,
        "release_gate": None,
        "overlap_barrier": None,
    }
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            start, end = map(int, self.headers["Range"][6:].split("-"))
            with lock:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
                state["ranges"].append((start, end))
                req_index = len(state["ranges"])
                fail = state["fail_once"]
                state["fail_once"] = False
                hold_after = state["hold_after"]
                release_gate = state["release_gate"]
                overlap_barrier = state["overlap_barrier"]
            try:
                if overlap_barrier is not None and req_index <= 2:
                    try:
                        overlap_barrier.wait(timeout=2.0)
                    except threading.BrokenBarrierError:
                        pass
                if (
                    hold_after is not None
                    and release_gate is not None
                    and req_index > hold_after
                ):
                    release_gate.wait(timeout=5)
                time.sleep(0.02)
                if fail:
                    self.send_error(503)
                    return
                if state["ignore"]:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(206)
                self.send_header(
                    "Content-Range",
                    f"bytes {start + int(state['bad_range'])}-{end}/{len(payload)}",
                )
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                self.wfile.write(payload[start : end + 1])
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                with lock:
                    state["active"] -= 1

    class Server(ThreadingHTTPServer):
        request_queue_size = 128

    server = Server(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/model", payload, state
    server.shutdown()
    thread.join()
    server.server_close()


def run(source, partial, threads=16, **kwargs):
    url, payload, _ = source
    task = ColabOneTask("download")
    task.transfer = ColabOneTransfer(len(payload), threads)
    parallel_file(
        url,
        {},
        partial,
        len(payload),
        hashlib.sha256(payload).hexdigest(),
        task,
        0,
        threads,
        chunk=1024,
        retry_delay=0.001,
        **kwargs,
    )
    return task


@pytest.mark.parametrize("threads", [16, 32])
def test_real_http_ranges_are_parallel_verified_and_bounded(source, tmp_path, threads):
    part = tmp_path / "model.part"
    source[2]["overlap_barrier"] = threading.Barrier(2)
    try:
        task = run(source, part, threads)
    finally:
        source[2]["overlap_barrier"] = None
    assert part.read_bytes() == source[1]
    assert 1 < source[2]["peak"] <= threads
    assert task.transfer.snapshot()["downloaded_bytes"] == len(source[1])
    assert task.transfer.snapshot()["connections"] == 0
    assert task.transfer.snapshot()["speed_bps"] > 0


def test_retry_and_sparse_resume_only_fetch_missing_ranges(source, tmp_path):
    url, payload, state = source
    part = tmp_path / "model.part"
    with part.open("wb") as f:
        f.truncate(len(payload))
        f.seek(1024)
        f.write(payload[1024:2048])
    digest = hashlib.sha256(payload).hexdigest()
    metadata_path(part).write_text(
        json.dumps(
            {"size": len(payload), "sha256": digest, "chunk": 1024, "completed": [1]}
        )
    )
    assert cached_bytes(part, len(payload), digest, 1024) == 1024
    state["fail_once"] = True
    task = run(source, part)
    assert part.read_bytes() == payload
    assert (1024, 2047) not in state["ranges"]
    assert any("重试" in line["message"] for line in task.logs)
    assert task.transfer.resumed == 1024


def test_cancel_retains_completed_ranges_and_can_resume(source, tmp_path):
    part = tmp_path / "model.part"
    url, payload, state = source
    digest = hashlib.sha256(payload).hexdigest()
    task = ColabOneTask("download")
    task.transfer = ColabOneTransfer(len(payload), 16)
    release_gate = threading.Event()
    state["hold_after"] = 4
    state["release_gate"] = release_gate
    try:
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(
                parallel_file, url, {}, part, len(payload), digest, task, 0, 16, 1024
            )
            deadline = time.monotonic() + 3
            while (
                cached_bytes(part, len(payload), digest, 1024) == 0
                and time.monotonic() < deadline
            ):
                time.sleep(0.005)
            task.request_cancel()
            release_gate.set()
            with pytest.raises(ColabOneCancelledError):
                future.result(timeout=3)
    finally:
        state["hold_after"] = None
        state["release_gate"] = None
        release_gate.set()
    completed = cached_bytes(part, len(payload), digest, 1024)
    assert 0 < completed < len(payload)
    task = run(source, part)
    assert task.transfer.resumed == completed
    assert part.read_bytes() == payload


def test_ignored_ranges_signal_fallback_and_never_mark_sparse_file_complete(
    source, tmp_path
):
    source[2]["ignore"] = True
    part = tmp_path / "model.part"
    with pytest.raises(ColabOneRangeUnsupportedError):
        run(source, part)
    assert (
        cached_bytes(part, len(source[1]), hashlib.sha256(source[1]).hexdigest(), 1024)
        == 0
    )


def test_wrong_ranges_cannot_be_committed(source, tmp_path):
    source[2]["bad_range"] = True
    part = tmp_path / "model.part"
    with pytest.raises(RuntimeError, match="下载失败"):
        run(source, part, attempts=1)
    assert not json.loads(metadata_path(part).read_text())["completed"]


def test_cached_bytes_returns_zero_for_oversized_partial_without_meta(tmp_path):
    part = tmp_path / "oversized.gguf.part"
    part.write_bytes(b"x" * 2048)
    digest = hashlib.sha256(b"a" * 1024).hexdigest()
    assert cached_bytes(part, 1024, digest, 512) == 0
    part.write_bytes(b"x" * 512)
    assert cached_bytes(part, 1024, digest, 512) == 512


def test_streaming_prefix_hasher_out_of_order_and_resumed(tmp_path):
    from server.download import ColabOnePrefixHasher

    payload = bytes((i * 37) % 256 for i in range(4096))
    part = tmp_path / "model.gguf.part"
    part.write_bytes(b"\x00" * len(payload))
    # Pre-populate chunk 0 as resumed on disk.
    with part.open("r+b") as handle:
        handle.seek(0)
        handle.write(payload[0:1024])
    task = ColabOneTask("download")
    hasher = ColabOnePrefixHasher(part, len(payload), 1024, {0}, task).start()
    # Write chunks 3, 2, 1 out of order while background hasher waits on chunk 1.
    for idx in (3, 2, 1):
        with part.open("r+b") as handle:
            handle.seek(idx * 1024)
            handle.write(payload[idx * 1024 : (idx + 1) * 1024])
        hasher.mark_ready(idx)
    assert hasher.finish() == hashlib.sha256(payload).hexdigest()


def test_multi_file_balanced_concurrency_and_async_verification(tmp_path):
    from server.download import ColabOneDownloadItem, download_files_parallel

    payloads = {
        "/shard1.gguf": bytes((i * 13 + 1) % 256 for i in range(8192)),
        "/shard2.gguf": bytes((i * 17 + 2) % 256 for i in range(8192)),
        "/shard3.gguf": bytes((i * 19 + 3) % 256 for i in range(8192)),
    }
    lock = threading.Lock()
    file_overlap = threading.Event()
    seen_first_paths: set[str] = set()
    state = {
        "active_conns": 0,
        "peak_conns": 0,
        "active_paths": {},
        "peak_concurrent_files": 0,
    }

    class MultiHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            data = payloads.get(self.path)
            if data is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()

        def do_GET(self):
            data = payloads.get(self.path)
            if data is None:
                self.send_error(404)
                return
            start, end = map(int, self.headers["Range"][6:].split("-"))
            wait_for_sibling_file = False
            with lock:
                state["active_conns"] += 1
                state["peak_conns"] = max(state["peak_conns"], state["active_conns"])
                state["active_paths"][self.path] = state["active_paths"].get(self.path, 0) + 1
                concurrent_files = sum(1 for cnt in state["active_paths"].values() if cnt > 0)
                state["peak_concurrent_files"] = max(
                    state["peak_concurrent_files"],
                    concurrent_files,
                )
                if not file_overlap.is_set():
                    seen_first_paths.add(self.path)
                    if concurrent_files >= 2 or len(seen_first_paths) >= 2:
                        file_overlap.set()
                    else:
                        wait_for_sibling_file = True
            try:
                if wait_for_sibling_file:
                    file_overlap.wait(timeout=2.0)
                time.sleep(0.025)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                self.wfile.write(data[start : end + 1])
            finally:
                with lock:
                    state["active_conns"] -= 1
                    state["active_paths"][self.path] -= 1

    class Server(ThreadingHTTPServer):
        request_queue_size = 128

    srv = Server(("127.0.0.1", 0), MultiHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        verified: list[str] = []
        items = []
        for idx, (path_key, data) in enumerate(payloads.items(), 1):
            name = path_key.lstrip("/")
            target = tmp_path / name
            items.append(
                ColabOneDownloadItem(
                    url=f"http://127.0.0.1:{srv.server_port}{path_key}",
                    headers={},
                    partial=target.with_name(name + ".part"),
                    target=target,
                    size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    display_name=name,
                    index=idx,
                    file_count=len(payloads),
                    on_verified=lambda n=name: verified.append(n),
                )
            )
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(sum(len(v) for v in payloads.values()), 6)
        task.transfer.count = len(items)
        seen_messages: list[str] = []
        orig_update = task.update

        def _spy_update(**kwargs):
            if "message" in kwargs:
                seen_messages.append(str(kwargs["message"]))
            return orig_update(**kwargs)

        task.update = _spy_update
        download_files_parallel(
            items,
            task,
            threads=6,
            max_concurrent_files=3,
            chunk=1024,
            retry_delay=0.001,
            enable_xet=False,
        )
        assert state["peak_concurrent_files"] >= 2
        assert any(
            "shard1.gguf、shard2.gguf" in m for m in seen_messages
        ), f"Expected distinct concurrent filenames in task messages, got: {seen_messages}"
        assert 1 < state["peak_conns"] <= 6
        assert sorted(verified) == ["shard1.gguf", "shard2.gguf", "shard3.gguf"]
        for path_key, data in payloads.items():
            target = tmp_path / path_key.lstrip("/")
            assert target.read_bytes() == data
            assert not target.with_name(target.name + ".part").exists()
        snap = task.transfer.snapshot()
        assert snap["completed_files"] == 3
        assert snap["downloaded_bytes"] == sum(len(v) for v in payloads.values())
        assert snap["connections"] == 0
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_cdn_redirect_pre_resolution_strips_auth_cross_origin(tmp_path):
    from server.download import ColabOneDownloadItem, download_files_parallel

    payload = bytes((i * 29) % 256 for i in range(4096))
    cdn_auth_headers: list[str | None] = []
    origin_head_auth: list[str | None] = []

    class CdnHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            cdn_auth_headers.append(self.headers.get("Authorization"))
            start, end = map(int, self.headers["Range"][6:].split("-"))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            self.wfile.write(payload[start : end + 1])

    cdn_srv = ThreadingHTTPServer(("127.0.0.1", 0), CdnHandler)
    cdn_th = threading.Thread(target=cdn_srv.serve_forever, daemon=True)
    cdn_th.start()

    class OriginHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            origin_head_auth.append(self.headers.get("Authorization"))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{cdn_srv.server_port}/signed/model.gguf")
            self.end_headers()

    origin_srv = ThreadingHTTPServer(("127.0.0.1", 0), OriginHandler)
    origin_th = threading.Thread(target=origin_srv.serve_forever, daemon=True)
    origin_th.start()
    try:
        target = tmp_path / "model.gguf"
        item = ColabOneDownloadItem(
            url=f"http://127.0.0.1:{origin_srv.server_port}/org/repo/resolve/rev/model.gguf",
            headers={"Authorization": "Bearer hf_test_secret_token"},
            partial=tmp_path / "model.gguf.part",
            target=target,
            size=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
            display_name="model.gguf",
            index=1,
            file_count=1,
        )
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(payload), 4)
        task.transfer.count = 1
        download_files_parallel(
            [item], task, threads=4, chunk=1024, retry_delay=0.001, enable_xet=False
        )
        assert target.read_bytes() == payload
        assert origin_head_auth == ["Bearer hf_test_secret_token"]
        assert cdn_auth_headers and all(h is None for h in cdn_auth_headers)
    finally:
        origin_srv.shutdown()
        origin_th.join()
        origin_srv.server_close()
        cdn_srv.shutdown()
        cdn_th.join()
        cdn_srv.server_close()


def test_xet_multi_file_streaming_and_partial_fallback_to_http(tmp_path, monkeypatch):
    from server import download as dl_mod
    from server.download import ColabOneDownloadItem, download_files_parallel

    payload_ok = bytes((i * 11 + 5) % 256 for i in range(4096))
    payload_fb = bytes((i * 23 + 7) % 256 for i in range(4096))
    hash_ok = "a" * 64
    hash_fb = "b" * 64
    http_ranges_requested: dict[str, list[tuple[int, int]]] = {}
    xet_config_seen: dict[str, object] = {}
    xet_active = {"now": 0, "peak": 0}
    xet_lock = threading.Lock()

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            if self.path == "/f1.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", hash_ok)
                self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
                self.send_header("Location", "/f1.gguf")
                self.end_headers()
            elif self.path == "/f2.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", hash_fb)
                self.send_header("X-Xet-Refresh-Route", "/api/xet-read-token")
                self.send_header("Location", "/f2.gguf")
                self.end_headers()
            else:
                self.send_error(404)

        def do_GET(self):
            if self.path == "/api/xet-read-token":
                self.send_response(200)
                self.send_header("X-Xet-Cas-Url", "https://cas.xethub.hf.co")
                self.send_header("X-Xet-Access-Token", "xet_jwt_token")
                self.send_header("X-Xet-Token-Expiration", str(int(time.time()) + 3600))
                self.end_headers()
                return
            data = payload_ok if self.path == "/f1.gguf" else payload_fb
            start, end = map(int, self.headers["Range"][6:].split("-"))
            http_ranges_requested.setdefault(self.path, []).append((start, end))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            self.wfile.write(data[start : end + 1])

    class FakeXetConfig:
        def __init__(self, vals=None):
            self.vals = dict(vals or {})

        def with_config(self, key_or_map, value=None):
            nxt = dict(self.vals)
            if isinstance(key_or_map, dict):
                nxt.update(key_or_map)
            else:
                nxt[key_or_map] = value
            return FakeXetConfig(nxt)

    class FakeXetFileInfo:
        def __init__(self, file_hash, file_size=None):
            self.hash = file_hash
            self.file_size = file_size

    xet_overlap = threading.Event()

    class FakeStream:
        def __init__(self, file_hash: str):
            self.file_hash = file_hash
            self.cancelled = False

        def cancel(self):
            self.cancelled = True

        def __iter__(self):
            wait_for_peer = False
            with xet_lock:
                xet_active["now"] += 1
                xet_active["peak"] = max(xet_active["peak"], xet_active["now"])
                if not xet_overlap.is_set():
                    if xet_active["now"] >= 2:
                        xet_overlap.set()
                    else:
                        wait_for_peer = True
            try:
                if wait_for_peer:
                    xet_overlap.wait(timeout=2.0)
                if self.file_hash == hash_ok:
                    for pos in range(0, len(payload_ok), 1024):
                        time.sleep(0.02)
                        yield payload_ok[pos : pos + 1024]
                else:
                    # Emit 2 full chunks (2048 bytes), then simulate transient CAS drop.
                    yield payload_fb[0:1024]
                    time.sleep(0.02)
                    yield payload_fb[1024:2048]
                    raise RuntimeError("simulated CAS drop")
            finally:
                with xet_lock:
                    xet_active["now"] -= 1

    class FakeStreamGroup:
        def download_stream(self, file_info, start=None, end=None):
            return FakeStream(file_info.hash)

        def abort(self):
            pass

        def finish(self):
            pass

    class FakeXetSession:
        def __init__(self, config=None):
            if config is not None:
                xet_config_seen.update(config.vals)

        def new_download_stream_group(self, **kwargs):
            return FakeStreamGroup()

    fake_xet = type(
        "FakeHfXet",
        (),
        {
            "XetConfig": FakeXetConfig,
            "XetSession": FakeXetSession,
            "XetFileInfo": FakeXetFileInfo,
        },
    )()

    monkeypatch.setattr(dl_mod, "_import_hf_xet", lambda: fake_xet)
    monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/f1.gguf",
                headers={},
                partial=tmp_path / "f1.gguf.part",
                target=tmp_path / "f1.gguf",
                size=len(payload_ok),
                sha256=hashlib.sha256(payload_ok).hexdigest(),
                display_name="f1.gguf",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/f2.gguf",
                headers={},
                partial=tmp_path / "f2.gguf.part",
                target=tmp_path / "f2.gguf",
                size=len(payload_fb),
                sha256=hashlib.sha256(payload_fb).hexdigest(),
                display_name="f2.gguf",
                index=2,
                file_count=2,
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(payload_ok) + len(payload_fb), 8)
        task.transfer.count = 2
        download_files_parallel(
            items,
            task,
            threads=8,
            max_concurrent_files=2,
            chunk=1024,
            retry_delay=0.001,
            enable_xet=True,
        )
        assert (tmp_path / "f1.gguf").read_bytes() == payload_ok
        assert (tmp_path / "f2.gguf").read_bytes() == payload_fb
        assert xet_active["peak"] >= 2
        assert xet_config_seen.get("telemetry.enabled") is False
        assert xet_config_seen.get("chunk_cache.size_bytes") == 0
        # f1 completed purely via Xet; f2 resumed via HTTP ONLY for chunks 2 and 3 (2048..4095).
        assert "/f1.gguf" not in http_ranges_requested
        assert sorted(http_ranges_requested.get("/f2.gguf", [])) == [
            (2048, 3071),
            (3072, 4095),
        ]
        assert task.transfer.snapshot()["backend"] == "mixed"
        assert any("自动回退 HTTP 多文件分块续传" in line["message"] for line in task.logs)
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_parse_xet_target_rejects_cross_origin_refresh_route():
    from server.download import _parse_xet_target_from_response

    fake_resp = type(
        "Resp",
        (),
        {
            "headers": {
                "X-Xet-Hash": "c" * 64,
                "X-Xet-Refresh-Route": "https://evil.example.com/steal-token",
            },
            "links": {},
        },
    )()
    assert (
        _parse_xet_target_from_response(
            fake_resp, "https://huggingface.co/org/repo/resolve/main/model.gguf"
        )
        is None
    )


def test_runtime_multi_file_download_incremental_receipt_and_fast_resume(
    tmp_path, monkeypatch
):
    from common.models import ModelSpec
    from server import download as dl_mod
    from server.runtime import ColabOneRuntime

    p1 = b"shard-one-payload-0123456789"
    p2 = b"shard-two-payload-abcdefghij"
    h1 = hashlib.sha256(p1).hexdigest()
    h2 = hashlib.sha256(p2).hexdigest()

    spec = ModelSpec(
        id="multi-shard-model",
        name="Multi Shard",
        files=[
            {
                "repo": "org/multi",
                "revision": "a" * 40,
                "path": "shard-00001-of-00002.gguf",
                "size": len(p1),
                "sha256": h1,
                "role": "model",
            },
            {
                "repo": "org/multi",
                "revision": "a" * 40,
                "path": "shard-00002-of-00002.gguf",
                "size": len(p2),
                "sha256": h2,
                "role": "shard",
            },
        ],
    )
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "presets.json").write_text(
        json.dumps([spec.model_dump()]), encoding="utf-8"
    )
    rt = ColabOneRuntime(tmp_path / "root", catalog)

    fail_second = {"fail": True}

    class FakeResp:
        def __init__(self, body: bytes):
            self.status_code = 200
            self.headers = {"Content-Length": str(len(body))}
            self._body = body

        def raise_for_status(self):
            pass

        def iter_content(self, _chunk_size):
            yield self._body

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeHttp:
        def get(self, url, **kwargs):
            if "00001-of-00002" in url:
                return FakeResp(p1)
            if fail_second["fail"]:
                raise OSError("temporary network drop on shard 2")
            return FakeResp(p2)

    rt.http = FakeHttp()
    monkeypatch.setattr(dl_mod, "is_xet_available", lambda env=None: False)

    # First run: shard 1 succeeds and writes incremental verified.json; shard 2 fails.
    task1 = ColabOneTask("download", spec.id)
    with pytest.raises(RuntimeError):
        rt._download(task1, spec, "", threads=16)

    model_dir = rt.models_dir / spec.id
    assert (model_dir / "shard-00001-of-00002.gguf").read_bytes() == p1
    partial_receipt = json.loads((model_dir / "verified.json").read_text(encoding="utf-8"))
    assert partial_receipt.get("shard-00001-of-00002.gguf") == h1
    assert not rt.installed(spec)

    # Second run: shard 1 is fast-skipped via verified.json without re-hashing!
    fail_second["fail"] = False
    sha_calls: list[str] = []
    orig_sha = rt.sha256
    monkeypatch.setattr(
        rt, "sha256", lambda path, task=None: (sha_calls.append(path.name), orig_sha(path, task))[1]
    )
    task2 = ColabOneTask("download", spec.id)
    rt._download(task2, spec, "", threads=16)
    assert rt.installed(spec)
    assert (model_dir / "shard-00002-of-00002.gguf").read_bytes() == p2
    assert "shard-00001-of-00002.gguf" not in sha_calls


def test_comfy_pack_manager_concurrent_model_downloads(tmp_path, monkeypatch):
    from server import download as dl_mod
    from server.comfy_packs import ColabOneComfyPackManager
    from server.runtime import ColabOneRuntime

    w1 = b"comfy-weight-one-" * 200
    w2 = b"comfy-weight-two-" * 200
    h1 = hashlib.sha256(w1).hexdigest()
    h2 = hashlib.sha256(w2).hexdigest()

    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "presets.json").write_text("[]", encoding="utf-8")
    rt = ColabOneRuntime(tmp_path / "root", catalog)

    lock = threading.Lock()
    active = {"now": 0, "peak": 0}
    both_active = threading.Event()

    class FakeResp:
        def __init__(self, body: bytes):
            self.status_code = 200
            self.headers = {"Content-Length": str(len(body))}
            self._body = body

        def raise_for_status(self):
            pass

        def iter_content(self, _chunk_size):
            wait_for_peer = False
            with lock:
                active["now"] += 1
                active["peak"] = max(active["peak"], active["now"])
                if not both_active.is_set():
                    if active["now"] >= 2:
                        both_active.set()
                    else:
                        wait_for_peer = True
            try:
                if wait_for_peer:
                    both_active.wait(timeout=2.0)
                time.sleep(0.03)
                yield self._body
            finally:
                with lock:
                    active["now"] -= 1

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeHttp:
        def get(self, url, **kwargs):
            return FakeResp(w1 if "dit.safetensors" in url else w2)

    rt.http = FakeHttp()
    monkeypatch.setattr(dl_mod, "is_xet_available", lambda env=None: False)

    mgr = ColabOneComfyPackManager(
        rt, tmp_path / "comfy_install", tmp_path / "comfy_models"
    )
    models = [
        {
            "repo": "org/comfy-pack",
            "revision": "a" * 40,
            "path": "dit.safetensors",
            "target_dir": "diffusion_models",
            "filename": "dit.safetensors",
            "size": len(w1),
            "sha256": h1,
        },
        {
            "repo": "org/comfy-pack",
            "revision": "a" * 40,
            "path": "vae.safetensors",
            "target_dir": "vae",
            "filename": "vae.safetensors",
            "size": len(w2),
            "sha256": h2,
        },
    ]
    task = ColabOneTask("comfyui_run")
    mgr._ensure_models(task, models, progress_range=(0.0, 0.5))
    assert active["peak"] >= 2
    assert mgr.is_model_verified(models[0])
    assert mgr.is_model_verified(models[1])
    assert task.transfer is None


def test_multi_file_range_unsupported_fallback_does_not_abort_sibling_file(tmp_path):
    from server.download import ColabOneDownloadItem, download_files_parallel

    p_no_range = bytes((i * 7 + 1) % 256 for i in range(4096))
    p_range = bytes((i * 13 + 3) % 256 for i in range(4096))

    class MixedRangeHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(200)
            self.end_headers()

        def do_GET(self):
            if self.path == "/norange.gguf":
                time.sleep(0.02)
                self.send_response(200)
                self.send_header("Content-Length", str(len(p_no_range)))
                self.end_headers()
                try:
                    self.wfile.write(p_no_range)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            if self.path == "/range.gguf":
                start, end = map(int, self.headers["Range"][6:].split("-"))
                time.sleep(0.015)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(p_range)}")
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                self.wfile.write(p_range[start : end + 1])
                return
            self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MixedRangeHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/norange.gguf",
                headers={},
                partial=tmp_path / "norange.gguf.part",
                target=tmp_path / "norange.gguf",
                size=len(p_no_range),
                sha256=hashlib.sha256(p_no_range).hexdigest(),
                display_name="norange.gguf",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/range.gguf",
                headers={},
                partial=tmp_path / "range.gguf.part",
                target=tmp_path / "range.gguf",
                size=len(p_range),
                sha256=hashlib.sha256(p_range).hexdigest(),
                display_name="range.gguf",
                index=2,
                file_count=2,
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(p_no_range) + len(p_range), 8)
        task.transfer.count = 2
        download_files_parallel(
            items,
            task,
            threads=8,
            max_concurrent_files=2,
            chunk=1024,
            retry_delay=0.001,
            enable_xet=False,
        )
        assert (tmp_path / "norange.gguf").read_bytes() == p_no_range
        assert (tmp_path / "range.gguf").read_bytes() == p_range
        assert any("自动切换为单连接下载" in line["message"] for line in task.logs)
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_signed_cdn_url_expiry_concurrent_reprobe_recovers_all_workers(tmp_path):
    from server.download import ColabOneDownloadItem, download_files_parallel

    payload = bytes((i * 31 + 9) % 256 for i in range(4096))
    lock = threading.Lock()
    head_calls = [0]

    class CdnHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/v1/model.gguf":
                time.sleep(0.02)
                self.send_error(403)
                return
            if self.path == "/v2/model.gguf":
                start, end = map(int, self.headers["Range"][6:].split("-"))
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                self.wfile.write(payload[start : end + 1])
                return
            self.send_error(404)

    cdn_srv = ThreadingHTTPServer(("127.0.0.1", 0), CdnHandler)
    cdn_th = threading.Thread(target=cdn_srv.serve_forever, daemon=True)
    cdn_th.start()

    class OriginHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            with lock:
                head_calls[0] += 1
                n = head_calls[0]
            version = "v1" if n == 1 else "v2"
            self.send_response(302)
            self.send_header(
                "Location", f"http://127.0.0.1:{cdn_srv.server_port}/{version}/model.gguf"
            )
            self.end_headers()

    origin_srv = ThreadingHTTPServer(("127.0.0.1", 0), OriginHandler)
    origin_th = threading.Thread(target=origin_srv.serve_forever, daemon=True)
    origin_th.start()
    try:
        target = tmp_path / "model.gguf"
        item = ColabOneDownloadItem(
            url=f"http://127.0.0.1:{origin_srv.server_port}/org/repo/resolve/rev/model.gguf",
            headers={"Authorization": "Bearer hf_test_token_12345"},
            partial=tmp_path / "model.gguf.part",
            target=target,
            size=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
            display_name="model.gguf",
            index=1,
            file_count=1,
        )
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(payload), 4)
        task.transfer.count = 1
        download_files_parallel(
            [item], task, threads=4, chunk=1024, retry_delay=0.001, enable_xet=False
        )
        assert target.read_bytes() == payload
        # Single-flight reprobe: 1 initial HEAD + 1 refresh HEAD even with 4 concurrent 403s.
        assert head_calls[0] == 2
    finally:
        origin_srv.shutdown()
        origin_th.join()
        origin_srv.server_close()
        cdn_srv.shutdown()
        cdn_th.join()
        cdn_srv.server_close()


def test_xet_post_verify_callback_error_never_triggers_http_redownload(
    tmp_path, monkeypatch
):
    from server import download as dl_mod
    from server.download import ColabOneDownloadItem, download_files_parallel

    payload = b"verified-xet-bytes-0123456789"
    http_get_hits = [0]

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(302)
            self.send_header("X-Xet-Hash", "d" * 64)
            self.send_header("X-Xet-Refresh-Route", "/api/xet-read-token")
            self.send_header("Location", "/model.gguf")
            self.end_headers()

        def do_GET(self):
            if self.path == "/api/xet-read-token":
                self.send_response(200)
                self.send_header("X-Xet-Cas-Url", "https://cas.xethub.hf.co")
                self.send_header("X-Xet-Access-Token", "tok")
                self.send_header("X-Xet-Token-Expiration", str(int(time.time()) + 3600))
                self.end_headers()
                return
            http_get_hits[0] += 1
            self.send_error(500)

    class FakeCfg:
        def with_config(self, *_a, **_k):
            return self

    class FakeInfo:
        def __init__(self, h, s=None):
            self.hash, self.file_size = h, s

    class FakeGroup:
        def download_stream(self, _info, **_k):
            return iter([payload])

        def abort(self):
            pass

        def finish(self):
            pass

    class FakeSess:
        def __init__(self, config=None):
            pass

        def new_download_stream_group(self, **_k):
            return FakeGroup()

    monkeypatch.setattr(
        dl_mod,
        "_import_hf_xet",
        lambda: type(
            "FakeXet",
            (),
            {"XetConfig": FakeCfg, "XetSession": FakeSess, "XetFileInfo": FakeInfo},
        )(),
    )
    monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        def failing_receipt():
            raise OSError("simulated receipt disk full")

        item = ColabOneDownloadItem(
            url=f"http://127.0.0.1:{srv.server_port}/model.gguf",
            headers={},
            partial=tmp_path / "model.gguf.part",
            target=tmp_path / "model.gguf",
            size=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
            display_name="model.gguf",
            index=1,
            file_count=1,
            on_verified=failing_receipt,
        )
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(payload), 4)
        task.transfer.count = 1
        with pytest.raises(OSError, match="simulated receipt disk full"):
            download_files_parallel(
                [item], task, threads=4, chunk=1024, retry_delay=0.001, enable_xet=True
            )
        assert http_get_hits[0] == 0
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_format_exception_label_redacts_secrets():
    from server.download import _format_exception_label

    out = _format_exception_label(
        RuntimeError("auth failed for Bearer secret_abc_123 and hf_SuperSecretToken99")
    )
    assert "secret_abc_123" not in out
    assert "SuperSecretToken99" not in out
    assert "Bearer ***" in out


def test_real_hf_xet_file_download_group_multi_file_offline_cas(tmp_path, monkeypatch):
    hf_xet = pytest.importorskip("hf_xet")
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    cas_endpoint = f"local://{tmp_path / 'local_cas'}"
    p1 = bytes((i * 17 + 3) % 256 for i in range(512 * 1024))
    p2 = bytes((i * 29 + 7) % 256 for i in range(1024 * 1024))
    src1 = tmp_path / "src1.gguf"
    src2 = tmp_path / "src2.gguf"
    src1.write_bytes(p1)
    src2.write_bytes(p2)

    seed_sess = hf_xet.XetSession(
        hf_xet.XetConfig().with_config("telemetry.enabled", False)
    )
    with seed_sess.new_upload_commit(endpoint=cas_endpoint) as commit:
        h1 = commit.start_upload_file(str(src1))
        h2 = commit.start_upload_file(str(src2))
    xet_hash_1 = h1.result().xet_info.hash
    xet_hash_2 = h2.result().xet_info.hash

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            if self.path == "/shard1.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", xet_hash_1)
                self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
                self.send_header("Location", "/shard1.gguf")
                self.end_headers()
            elif self.path == "/shard2.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", xet_hash_2)
                self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
                self.send_header("Location", "/shard2.gguf")
                self.end_headers()
            else:
                self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _sess, _route, _hdrs: ColabOneXetConnectionInfo(
                endpoint=cas_endpoint,
                access_token="offline_test_token",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        verified: list[str] = []
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/shard1.gguf",
                headers={},
                partial=out_dir / "shard1.gguf.part",
                target=out_dir / "shard1.gguf",
                size=len(p1),
                sha256=hashlib.sha256(p1).hexdigest(),
                display_name="shard1.gguf",
                index=1,
                file_count=2,
                on_verified=lambda: verified.append("shard1.gguf"),
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/shard2.gguf",
                headers={},
                partial=out_dir / "shard2.gguf.part",
                target=out_dir / "shard2.gguf",
                size=len(p2),
                sha256=hashlib.sha256(p2).hexdigest(),
                display_name="shard2.gguf",
                index=2,
                file_count=2,
                on_verified=lambda: verified.append("shard2.gguf"),
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(p1) + len(p2), 32)
        task.transfer.count = 2
        download_files_parallel(
            items,
            task,
            threads=32,
            max_concurrent_files=2,
            chunk=256 * 1024,
            enable_xet=True,
        )
        assert (out_dir / "shard1.gguf").read_bytes() == p1
        assert (out_dir / "shard2.gguf").read_bytes() == p2
        assert sorted(verified) == ["shard1.gguf", "shard2.gguf"]
        snap = task.transfer.snapshot()
        assert snap["backend"] == "xet"
        assert snap["completed_files"] == 2
        assert snap["downloaded_bytes"] == len(p1) + len(p2)
        assert snap["connections"] == 0
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_xet_file_download_group_reports_mid_flight_progress_with_callable_task_id(
    tmp_path, monkeypatch
):
    """Regression test: handle.task_id() is a method in hf_xet; mid-flight progress must advance before files finish."""
    import types
    from pathlib import Path
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    p1 = bytes((i * 11 + 5) % 256 for i in range(512 * 1024))
    p2 = bytes((i * 23 + 9) % 256 for i in range(512 * 1024))
    hash_a = "a" * 64
    hash_b = "b" * 64
    payloads = {hash_a: p1, hash_b: p2}

    class FakeUniqueId:
        def __init__(self, num: int):
            self._num = num

        def __str__(self) -> str:
            return f"UniqueId({self._num})"

        def __repr__(self) -> str:
            return f"UniqueId({self._num})"

    class FakeGroupReport:
        def __init__(self, total_bytes_completed: int):
            self.total_bytes_completed = total_bytes_completed

    class FakeItemReport:
        def __init__(self, bytes_completed: int, item_name: str, total_bytes: int):
            self.bytes_completed = bytes_completed
            self.item_name = item_name
            self.total_bytes = total_bytes

    mid_checked = threading.Event()
    release_finish = threading.Event()
    observed_mid: dict[str, float | int] = {}

    class FakeFileHandle:
        def __init__(self, uid: FakeUniqueId, done_evt: threading.Event):
            self._uid = uid
            self._done = done_evt

        def task_id(self) -> FakeUniqueId:
            # Mirrors real hf_xet.XetFileDownload.task_id() method signature.
            return self._uid

        def result(self):
            self._done.wait(timeout=5.0)
            return None

    class FakeFileDownloadGroup:
        def __init__(self, progress_callback=None, **_kwargs):
            self._cb = progress_callback
            self._next_id = 10
            self._entries: list[tuple[FakeUniqueId, str, str, int, threading.Event]] = []

        def start_download_file(self, file_info, dest_path: str):
            uid = FakeUniqueId(self._next_id)
            self._next_id += 1
            done_evt = threading.Event()
            self._entries.append((uid, file_info.hash, dest_path, file_info.file_size, done_evt))
            return FakeFileHandle(uid, done_evt)

        def wait_to_finish(self):
            # Emit a mid-flight callback BEFORE any handle.result() finishes.
            assert self._cb is not None
            e1, e2 = self._entries
            half1 = e1[3] // 2
            quarter2 = e2[3] // 4
            self._cb(
                FakeGroupReport(half1 + quarter2),
                {
                    # File 1 must match via callable handle.task_id() (item_name intentionally differs).
                    e1[0]: FakeItemReport(half1, "different_display_label", e1[3]),
                    # File 2 verifies fallback matching via resolved item_name path.
                    FakeUniqueId(9999): FakeItemReport(quarter2, e2[2], e2[3]),
                },
            )
            mid_checked.set()
            assert release_finish.wait(timeout=5.0)
            for uid, fhash, dest_path, _sz, done_evt in self._entries:
                Path(dest_path).write_bytes(payloads[fhash])
                done_evt.set()
            self._cb(
                FakeGroupReport(e1[3] + e2[3]),
                {
                    e1[0]: FakeItemReport(e1[3], e1[2], e1[3]),
                    e2[0]: FakeItemReport(e2[3], e2[2], e2[3]),
                },
            )

        def abort(self):
            release_finish.set()
            for *_, done_evt in self._entries:
                done_evt.set()

    class FakeXetConfig:
        def with_config(self, _updates, *_args):
            return self

    class FakeXetFileInfo:
        def __init__(self, file_hash: str, file_size: int):
            self.hash = file_hash
            self.file_size = file_size

    class FakeXetSession:
        def __init__(self, config=None):
            self.config = config

        def new_file_download_group(self, **kwargs):
            return FakeFileDownloadGroup(**kwargs)

    fake_xet = types.SimpleNamespace(
        XetConfig=FakeXetConfig,
        XetSession=FakeXetSession,
        XetFileInfo=FakeXetFileInfo,
    )

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            fhash = hash_a if self.path == "/a.gguf" else hash_b
            self.send_response(302)
            self.send_header("X-Xet-Hash", fhash)
            self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
            self.send_header("Location", self.path)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_import_hf_xet", lambda: fake_xet)
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _sess, _route, _hdrs: ColabOneXetConnectionInfo(
                endpoint="https://cas.example.test",
                access_token="tok",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/a.gguf",
                headers={},
                partial=out_dir / "a.gguf.part",
                target=out_dir / "a.gguf",
                size=len(p1),
                sha256=hashlib.sha256(p1).hexdigest(),
                display_name="a.gguf",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/b.gguf",
                headers={},
                partial=out_dir / "b.gguf.part",
                target=out_dir / "b.gguf",
                size=len(p2),
                sha256=hashlib.sha256(p2).hexdigest(),
                display_name="b.gguf",
                index=2,
                file_count=2,
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(p1) + len(p2), 32)
        task.transfer.count = 2

        def _observer():
            if mid_checked.wait(timeout=5.0):
                snap = task.transfer.snapshot()
                observed_mid["downloaded_bytes"] = snap["downloaded_bytes"]
                observed_mid["completed_files"] = snap["completed_files"]
                observed_mid["progress"] = task.progress
            release_finish.set()

        obs = threading.Thread(target=_observer, daemon=True)
        obs.start()
        download_files_parallel(
            items,
            task,
            threads=32,
            max_concurrent_files=2,
            chunk=256 * 1024,
            enable_xet=True,
        )
        obs.join(timeout=5.0)
        expected_mid = len(p1) // 2 + len(p2) // 4
        assert observed_mid["completed_files"] == 0
        assert observed_mid["downloaded_bytes"] == expected_mid
        assert abs(float(observed_mid["progress"]) - expected_mid / (len(p1) + len(p2))) < 1e-6
        assert (out_dir / "a.gguf").read_bytes() == p1
        assert (out_dir / "b.gguf").read_bytes() == p2
    finally:
        release_finish.set()
        srv.shutdown()
        th.join()
        srv.server_close()


def test_prefix_hasher_opens_files_with_o_binary_when_available(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    from server.download import ColabOnePrefixHasher

    payload = b"\x00\x1a\r\n" * 512  # includes Ctrl-Z (0x1A) and CRLF bytes sensitive to Windows text mode
    partial = tmp_path / "binary.gguf.part"
    partial.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()

    native_o_binary = getattr(os, "O_BINARY", 0)
    expected_o_binary = native_o_binary or 0x8000
    real_open = os.open
    seen_flags: list[int] = []

    def tracking_open(path, flags, *args, **kwargs):
        if Path(path) == partial:
            seen_flags.append(flags)
            if not native_o_binary:
                flags &= ~expected_o_binary
        return real_open(path, flags, *args, **kwargs)

    if not native_o_binary:
        monkeypatch.setattr(os, "O_BINARY", expected_o_binary, raising=False)
    monkeypatch.setattr(os, "open", tracking_open)

    # Chunk mode
    hasher_chunk = ColabOnePrefixHasher(
        partial, len(payload), 1024, {0, 1}, ColabOneTask("download")
    ).start()
    assert hasher_chunk.finish() == expected

    # Byte-stream mode
    hasher_byte = ColabOnePrefixHasher(
        partial,
        len(payload),
        1024,
        set(),
        ColabOneTask("download"),
        initial_prefix_bytes=len(payload),
        byte_mode=True,
    ).start()
    assert hasher_byte.finish() == expected

    assert len(seen_flags) == 2
    assert all((flags & expected_o_binary) == expected_o_binary for flags in seen_flags)


def test_real_hf_xet_cancel_cleans_sparse_partial_and_crash_journal_prevents_corrupt_resume(
    tmp_path, monkeypatch
):
    import os
    from common.files import atomic_json
    hf_xet = pytest.importorskip("hf_xet")
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        cached_bytes,
        download_files_parallel,
        metadata_path,
    )
    from server.runtime import ColabOneCancelledError

    cas_endpoint = f"local://{tmp_path / 'local_cas'}"
    payload = os.urandom(96 * 1024 * 1024)
    src = tmp_path / "src.gguf"
    src.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    seed_sess = hf_xet.XetSession(
        hf_xet.XetConfig().with_config("telemetry.enabled", False)
    )
    with seed_sess.new_upload_commit(endpoint=cas_endpoint) as commit:
        h1 = commit.start_upload_file(str(src))
    xet_hash = h1.result().xet_info.hash

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(302)
            self.send_header("X-Xet-Hash", xet_hash)
            self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
            self.send_header("Location", "/big.gguf")
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _sess, _route, _hdrs: ColabOneXetConnectionInfo(
                endpoint=cas_endpoint,
                access_token="offline_test_token",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        partial = out_dir / "big.gguf.part"
        target = out_dir / "big.gguf"

        # 1. Simulate a SIGKILL crash mid-flight leaving a sparse zero-holed partial
        #    alongside the empty completed ranges journal written before Xet starts.
        partial.write_bytes(b"\x00" * (16 * 1024 * 1024))
        atomic_json(
            metadata_path(partial),
            {"size": len(payload), "sha256": digest, "chunk": 4 * 1024 * 1024, "completed": []},
        )
        assert cached_bytes(partial, len(payload), digest, chunk=4 * 1024 * 1024) == 0
        assert dl_mod._contiguous_prefix_offset(
            partial, len(payload), digest, chunk=4 * 1024 * 1024
        ) == (True, 0)

        # 2. Trigger cancel mid-flight during real XetFileDownloadGroup and verify cleanup.
        task_cancel = ColabOneTask("download")
        task_cancel.transfer = ColabOneTransfer(len(payload), 16)
        task_cancel.transfer.count = 1
        orig_new_group = hf_xet.XetSession.new_file_download_group

        cancelled_flag = [False]

        def _cancelling_group(self, **kwargs):
            orig_cb = kwargs.get("progress_callback")

            def _wrapped_cb(g, items):
                if orig_cb is not None:
                    orig_cb(g, items)
                if not cancelled_flag[0] and items:
                    cancelled_flag[0] = True
                    # Signal cancel from a separate thread to avoid self-joining Rust progress thread.
                    threading.Thread(
                        target=task_cancel.request_cancel, daemon=True
                    ).start()

            kwargs["progress_callback"] = _wrapped_cb
            kwargs["progress_interval_ms"] = 2
            return orig_new_group(self, **kwargs)

        item = ColabOneDownloadItem(
            url=f"http://127.0.0.1:{srv.server_port}/big.gguf",
            headers={},
            partial=partial,
            target=target,
            size=len(payload),
            sha256=digest,
            display_name="big.gguf",
            index=1,
            file_count=1,
        )
        monkeypatch.setattr(hf_xet.XetSession, "new_file_download_group", _cancelling_group)
        was_cancelled = False
        try:
            download_files_parallel(
                [item],
                task_cancel,
                threads=16,
                max_concurrent_files=1,
                chunk=4 * 1024 * 1024,
                enable_xet=True,
            )
            # Fast local disk may occasionally finish before cancel runs; if so target must be intact.
            assert target.exists() and target.read_bytes() == payload
        except ColabOneCancelledError:
            was_cancelled = True
            assert not partial.exists()
            assert not metadata_path(partial).exists()
            assert not target.exists()
        assert cancelled_flag[0] or was_cancelled

        # 3. Retry cleanly from scratch and verify exact payload & SHA-256.
        monkeypatch.setattr(hf_xet.XetSession, "new_file_download_group", orig_new_group)
        if target.exists():
            target.unlink()
        task_ok = ColabOneTask("download")
        task_ok.transfer = ColabOneTransfer(len(payload), 16)
        task_ok.transfer.count = 1
        download_files_parallel(
            [item],
            task_ok,
            threads=16,
            max_concurrent_files=1,
            chunk=4 * 1024 * 1024,
            enable_xet=True,
        )
        assert target.read_bytes() == payload
        assert not partial.exists()
        assert not metadata_path(partial).exists()
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_real_hf_xet_partial_file_failure_falls_back_to_http_while_sibling_succeeds(
    tmp_path, monkeypatch
):
    hf_xet = pytest.importorskip("hf_xet")
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    cas_endpoint = f"local://{tmp_path / 'local_cas'}"
    p1 = bytes((i * 13 + 7) % 256 for i in range(512 * 1024))
    p2 = bytes((i * 31 + 11) % 256 for i in range(600 * 1024))
    src1 = tmp_path / "src1.gguf"
    src1.write_bytes(p1)

    seed_sess = hf_xet.XetSession(
        hf_xet.XetConfig().with_config("telemetry.enabled", False)
    )
    with seed_sess.new_upload_commit(endpoint=cas_endpoint) as commit:
        h1 = commit.start_upload_file(str(src1))
    valid_xet_hash = h1.result().xet_info.hash
    missing_xet_hash = "0" * 64

    http_gets: list[str] = []

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            if self.path == "/ok.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", valid_xet_hash)
                self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
                self.send_header("Location", "/ok.gguf")
                self.end_headers()
            elif self.path == "/fallback.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", missing_xet_hash)
                self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
                self.send_header("Location", "/fallback.gguf")
                self.end_headers()
            else:
                self.send_error(404)

        def do_GET(self):
            http_gets.append(self.path)
            data = p2 if self.path == "/fallback.gguf" else p1
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):
                start_s, end_s = rng[6:].split("-", 1)
                start = int(start_s)
                end = int(end_s) if end_s else len(data) - 1
                body = data[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _sess, _route, _hdrs: ColabOneXetConnectionInfo(
                endpoint=cas_endpoint,
                access_token="offline_test_token",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/ok.gguf",
                headers={},
                partial=out_dir / "ok.gguf.part",
                target=out_dir / "ok.gguf",
                size=len(p1),
                sha256=hashlib.sha256(p1).hexdigest(),
                display_name="ok.gguf",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/fallback.gguf",
                headers={},
                partial=out_dir / "fallback.gguf.part",
                target=out_dir / "fallback.gguf",
                size=len(p2),
                sha256=hashlib.sha256(p2).hexdigest(),
                display_name="fallback.gguf",
                index=2,
                file_count=2,
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(p1) + len(p2), 16)
        task.transfer.count = 2
        download_files_parallel(
            items,
            task,
            threads=16,
            max_concurrent_files=2,
            chunk=256 * 1024,
            enable_xet=True,
        )
        assert (out_dir / "ok.gguf").read_bytes() == p1
        assert (out_dir / "fallback.gguf").read_bytes() == p2
        assert "/ok.gguf" not in http_gets
        assert "/fallback.gguf" in http_gets
        snap = task.transfer.snapshot()
        assert snap["backend"] == "mixed"
        assert snap["completed_files"] == 2
        assert snap["downloaded_bytes"] == len(p1) + len(p2)
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_real_hf_xet_many_shards_caps_active_files_and_verifies_all(
    tmp_path, monkeypatch
):
    hf_xet = pytest.importorskip("hf_xet")
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    cas_endpoint = f"local://{tmp_path / 'local_cas'}"
    payloads = [
        bytes((i * (idx * 7 + 3) + idx) % 256 for i in range(256 * 1024))
        for idx in range(1, 6)
    ]
    hashes: dict[int, str] = {}
    seed_sess = hf_xet.XetSession(
        hf_xet.XetConfig().with_config("telemetry.enabled", False)
    )
    with seed_sess.new_upload_commit(endpoint=cas_endpoint) as commit:
        handles = []
        for idx, data in enumerate(payloads, 1):
            src = tmp_path / f"src_{idx}.bin"
            src.write_bytes(data)
            handles.append((idx, commit.start_upload_file(str(src))))
    for idx, handle in handles:
        hashes[idx] = handle.result().xet_info.hash

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            idx = int(self.path.strip("/").split(".")[0])
            self.send_response(302)
            self.send_header("X-Xet-Hash", hashes[idx])
            self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
            self.send_header("Location", self.path)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _sess, _route, _hdrs: ColabOneXetConnectionInfo(
                endpoint=cas_endpoint,
                access_token="offline_test_token",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/{idx}.bin",
                headers={},
                partial=out_dir / f"{idx}.bin.part",
                target=out_dir / f"{idx}.bin",
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                display_name=f"shard-{idx}.bin",
                index=idx,
                file_count=len(payloads),
            )
            for idx, data in enumerate(payloads, 1)
        ]
        task = ColabOneTask("download")
        total = sum(len(d) for d in payloads)
        task.transfer = ColabOneTransfer(total, 16)
        task.transfer.count = len(payloads)
        download_files_parallel(
            items,
            task,
            threads=16,
            max_concurrent_files=2,
            chunk=128 * 1024,
            enable_xet=True,
        )
        for idx, data in enumerate(payloads, 1):
            assert (out_dir / f"{idx}.bin").read_bytes() == data
        snap = task.transfer.snapshot()
        assert snap["backend"] == "xet"
        assert snap["completed_files"] == len(payloads)
        assert snap["downloaded_bytes"] == total
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()


def test_chunk_journal_thread_start_failure_never_deadlocks_flush_lock(
    tmp_path, monkeypatch
):
    from server.download import ColabOneChunkJournal

    meta = tmp_path / "m.part.ranges.json"
    journal = ColabOneChunkJournal(
        meta,
        {"size": 1024, "sha256": "abc", "chunk": 256},
        {0},
        fd=None,
        flush_interval=0.05,
        max_pending=1,
    )

    def _fail_start(self):
        raise RuntimeError("cannot start thread")

    monkeypatch.setattr(threading.Thread, "start", _fail_start)
    with pytest.raises(RuntimeError, match="cannot start thread"):
        journal.record_written(1)
    # Lock must have been released so forced flush completes without deadlocking.
    journal.flush(force=True)
    assert journal.completed_snapshot() == {0, 1}


def test_zero_byte_file_download_creates_empty_verified_target(tmp_path):
    from server.download import ColabOneDownloadItem, download_files_parallel

    empty_sha = hashlib.sha256(b"").hexdigest()
    item = ColabOneDownloadItem(
        url="https://example.test/empty.txt",
        headers={},
        partial=tmp_path / "empty.txt.part",
        target=tmp_path / "empty.txt",
        size=0,
        sha256=empty_sha,
        display_name="empty.txt",
        index=1,
        file_count=1,
    )
    task = ColabOneTask("download")
    task.transfer = ColabOneTransfer(0, 4)
    task.transfer.count = 1
    download_files_parallel([item], task, threads=4, get=lambda *a, **k: None)
    assert (tmp_path / "empty.txt").exists()
    assert (tmp_path / "empty.txt").read_bytes() == b""


def test_mixed_xet_and_http_sibling_failure_aborts_xet_cleanly_without_hanging(
    tmp_path, monkeypatch
):
    """Regression test: when a sibling HTTP file fails in mixed mode, global_abort cleanly aborts Xet."""
    import types
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
        metadata_path,
    )

    p_xet = b"X" * (256 * 1024)
    p_http = b"H" * (256 * 1024)
    aborted = threading.Event()
    started = threading.Event()

    class FakeHandle:
        def task_id(self):
            return "UniqueId(1)"

        def try_result(self):
            if aborted.is_set():
                raise RuntimeError("User cancelled: aborted")
            return None

        def result(self):
            aborted.wait(timeout=5.0)
            raise RuntimeError("User cancelled: aborted")

    class FakeGroup:
        def start_download_file(self, _info, dest_path):
            from pathlib import Path

            Path(dest_path).write_bytes(b"\x00" * 4096)
            started.set()
            return FakeHandle()

        def wait_to_finish(self):
            aborted.wait(timeout=5.0)
            raise RuntimeError("User cancelled: aborted")

        def abort(self):
            aborted.set()

    class FakeCfg:
        def with_config(self, *_a):
            return self

    class FakeSess:
        def __init__(self, config=None):
            pass

        def new_file_download_group(self, **_kw):
            return FakeGroup()

    class FakeInfo:
        def __init__(self, h, sz):
            self.hash = h
            self.file_size = sz

    fake_xet = types.SimpleNamespace(
        XetConfig=FakeCfg, XetSession=FakeSess, XetFileInfo=FakeInfo
    )

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            if self.path == "/xet.gguf":
                self.send_response(302)
                self.send_header("X-Xet-Hash", "c" * 64)
                self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
                self.send_header("Location", "/xet.gguf")
                self.end_headers()
            else:
                self.send_response(200)
                self.send_header("Content-Length", str(len(p_http)))
                self.end_headers()

        def do_GET(self):
            started.wait(timeout=2.0)
            self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_import_hf_xet", lambda: fake_xet)
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _s, _r, _h: ColabOneXetConnectionInfo(
                endpoint="https://cas.example.test",
                access_token="tok",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out = tmp_path / "out"
        out.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/xet.gguf",
                headers={},
                partial=out / "xet.gguf.part",
                target=out / "xet.gguf",
                size=len(p_xet),
                sha256=hashlib.sha256(p_xet).hexdigest(),
                display_name="xet.gguf",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/plain.gguf",
                headers={},
                partial=out / "plain.gguf.part",
                target=out / "plain.gguf",
                size=len(p_http),
                sha256=hashlib.sha256(p_http).hexdigest(),
                display_name="plain.gguf",
                index=2,
                file_count=2,
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(len(p_xet) + len(p_http), 16)
        task.transfer.count = 2
        with pytest.raises(RuntimeError, match="404"):
            download_files_parallel(
                items,
                task,
                threads=16,
                max_concurrent_files=2,
                chunk=128 * 1024,
                enable_xet=True,
                attempts=1,
            )
        assert aborted.is_set()
        assert not (out / "xet.gguf.part").exists()
        assert not metadata_path(out / "xet.gguf.part").exists()
    finally:
        aborted.set()
        srv.shutdown()
        th.join()
        srv.server_close()


def test_xet_file_download_group_reports_early_wire_transfer_speed_and_progress_before_disk_flush(
    tmp_path, monkeypatch
):
    """During initial XORB buffer warmup (total_bytes_completed == 0, total_transfer_bytes_completed > 0),
    live speed and downloaded bytes must advance immediately without double-counting once disk writes land."""
    import types
    from pathlib import Path
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    p1 = bytes((i * 19 + 1) % 256 for i in range(512 * 1024))
    p2 = bytes((i * 37 + 3) % 256 for i in range(512 * 1024))
    hash_a = "d" * 64
    hash_b = "e" * 64
    payloads = {hash_a: p1, hash_b: p2}
    total_sz = len(p1) + len(p2)

    class FakeGroupReport:
        def __init__(self, done: int, total: int, xfer_done: int, xfer_total: int):
            self.total_bytes_completed = done
            self.total_bytes = total
            self.total_transfer_bytes_completed = xfer_done
            self.total_transfer_bytes = xfer_total

    class FakeItemReport:
        def __init__(self, done: int, name: str, total: int):
            self.bytes_completed = done
            self.item_name = name
            self.total_bytes = total

    warmup_seen = threading.Event()
    release_flush = threading.Event()
    flush_seen = threading.Event()
    release_finish = threading.Event()
    obs_warmup: dict[str, float | int] = {}
    obs_flush: dict[str, float | int] = {}

    class FakeHandle:
        def __init__(self, uid: str, done_evt: threading.Event):
            self._uid = uid
            self._done = done_evt

        def task_id(self) -> str:
            return self._uid

        def result(self):
            self._done.wait(timeout=5.0)
            return None

    class FakeGroup:
        def __init__(self, progress_callback=None, **_kwargs):
            self._cb = progress_callback
            self._entries: list[tuple[str, str, str, int, threading.Event]] = []

        def start_download_file(self, info, dest_path: str):
            uid = f"UniqueId({len(self._entries) + 1})"
            ev = threading.Event()
            self._entries.append((uid, info.hash, dest_path, info.file_size, ev))
            return FakeHandle(uid, ev)

        def wait_to_finish(self):
            assert self._cb is not None
            e1, e2 = self._entries
            # Phase 1: hf_xet has only fetched the first 256 KiB reconstruction batch
            # (total_transfer_bytes == 256 KiB << total_bytes == 1024 KiB) and received
            # 128 KiB over the wire into Rust's buffer while 0 bytes flushed to disk yet.
            # Progress MUST report exact raw 128 KiB (12.5%), NOT inflate to 50%!
            self._cb(
                FakeGroupReport(0, total_sz, 128 * 1024, 256 * 1024),
                {
                    e1[0]: FakeItemReport(0, e1[2], e1[3]),
                    e2[0]: FakeItemReport(0, e2[2], e2[3]),
                },
            )
            warmup_seen.set()
            assert release_flush.wait(timeout=5.0)

            # Phase 2: 256 KiB flushed to disk on file 1 while 512 KiB total received over wire.
            self._cb(
                FakeGroupReport(256 * 1024, total_sz, 512 * 1024, total_sz),
                {
                    e1[0]: FakeItemReport(256 * 1024, e1[2], e1[3]),
                    e2[0]: FakeItemReport(0, e2[2], e2[3]),
                },
            )
            flush_seen.set()
            assert release_finish.wait(timeout=5.0)

            for uid, fh, dest, _sz, ev in self._entries:
                Path(dest).write_bytes(payloads[fh])
                ev.set()
            self._cb(
                FakeGroupReport(total_sz, total_sz, total_sz, total_sz),
                {
                    e1[0]: FakeItemReport(e1[3], e1[2], e1[3]),
                    e2[0]: FakeItemReport(e2[3], e2[2], e2[3]),
                },
            )

        def abort(self):
            release_flush.set()
            release_finish.set()
            for *_, ev in self._entries:
                ev.set()

    class FakeCfg:
        def with_config(self, *_a):
            return self

    class FakeSess:
        def __init__(self, config=None):
            pass

        def new_file_download_group(self, **kw):
            return FakeGroup(**kw)

    class FakeInfo:
        def __init__(self, h, sz):
            self.hash = h
            self.file_size = sz

    fake_xet = types.SimpleNamespace(
        XetConfig=FakeCfg, XetSession=FakeSess, XetFileInfo=FakeInfo
    )

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(302)
            self.send_header("X-Xet-Hash", hash_a if self.path == "/a" else hash_b)
            self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
            self.send_header("Location", self.path)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_import_hf_xet", lambda: fake_xet)
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _s, _r, _h: ColabOneXetConnectionInfo(
                endpoint="https://cas.example.test",
                access_token="tok",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out = tmp_path / "out"
        out.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/a",
                headers={},
                partial=out / "a.part",
                target=out / "a",
                size=len(p1),
                sha256=hashlib.sha256(p1).hexdigest(),
                display_name="a.gguf",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/b",
                headers={},
                partial=out / "b.part",
                target=out / "b",
                size=len(p2),
                sha256=hashlib.sha256(p2).hexdigest(),
                display_name="b.gguf",
                index=2,
                file_count=2,
            ),
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(total_sz, 32)
        task.transfer.count = 2

        def _observer():
            if warmup_seen.wait(timeout=5.0):
                s1 = task.transfer.snapshot()
                obs_warmup["downloaded_bytes"] = s1["downloaded_bytes"]
                obs_warmup["speed_bps"] = s1["speed_bps"]
                obs_warmup["progress"] = task.progress
            release_flush.set()
            if flush_seen.wait(timeout=5.0):
                s2 = task.transfer.snapshot()
                obs_flush["downloaded_bytes"] = s2["downloaded_bytes"]
                obs_flush["speed_bps"] = s2["speed_bps"]
                obs_flush["progress"] = task.progress
            release_finish.set()

        obs = threading.Thread(target=_observer, daemon=True)
        obs.start()
        download_files_parallel(
            items,
            task,
            threads=32,
            max_concurrent_files=2,
            chunk=256 * 1024,
            enable_xet=True,
        )
        obs.join(timeout=5.0)

        assert obs_warmup["downloaded_bytes"] == 128 * 1024
        assert float(obs_warmup["speed_bps"]) > 0
        assert abs(float(obs_warmup["progress"]) - 0.125) < 1e-6
        # When disk flush lands, total must reflect 512 KiB cleanly without double counting!
        assert obs_flush["downloaded_bytes"] == 512 * 1024
        assert abs(float(obs_flush["progress"]) - 0.5) < 1e-6
        # Final received wire bytes must equal exact total_sz (zero double-counting).
        assert task.transfer.received == total_sz
        assert (out / "a").read_bytes() == p1
        assert (out / "b").read_bytes() == p2
    finally:
        release_flush.set()
        release_finish.set()
        srv.shutdown()
        th.join()
        srv.server_close()


def test_xet_out_of_order_scheduling_caps_active_files_to_max_concurrent_files(
    tmp_path, monkeypatch
):
    """When Rust Xet schedules queued files (e.g. #5 and #6) before pre-filled 0-byte
    files (#2 and #4), active_files must stay capped at max_concurrent_files instead of inflating to 6."""
    import types
    from pathlib import Path
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    payloads: dict[str, bytes] = {}
    hashes: list[str] = []
    for i in range(7):
        h = f"{i + 1:x}" * 64
        hashes.append(h)
        payloads[h] = bytes(((j * (i + 7)) + i) % 256 for j in range(128 * 1024))
    total_sz = sum(len(b) for b in payloads.values())

    class FakeGroupReport:
        def __init__(self, done: int, total: int, xfer_done: int, xfer_total: int):
            self.total_bytes_completed = done
            self.total_bytes = total
            self.total_transfer_bytes_completed = xfer_done
            self.total_transfer_bytes = xfer_total

    class FakeItemReport:
        def __init__(self, done: int, name: str, total: int):
            self.bytes_completed = done
            self.item_name = name
            self.total_bytes = total

    mid_seen = threading.Event()
    release_finish = threading.Event()
    observed: dict[str, object] = {}

    class FakeHandle:
        def __init__(self, uid: str, done_evt: threading.Event):
            self._uid = uid
            self._done = done_evt

        def task_id(self) -> str:
            return self._uid

        def result(self):
            self._done.wait(timeout=5.0)
            return None

    class FakeGroup:
        def __init__(self, progress_callback=None, **_kwargs):
            self._cb = progress_callback
            self._entries: list[tuple[str, str, str, int, threading.Event]] = []

        def start_download_file(self, info, dest_path: str):
            uid = f"UniqueId({len(self._entries) + 1})"
            ev = threading.Event()
            self._entries.append((uid, info.hash, dest_path, info.file_size, ev))
            return FakeHandle(uid, ev)

        def wait_to_finish(self):
            assert self._cb is not None
            # Simulate Rust Tokio admitting shards 1, 3, 5, 6 (0-based indices 0, 2, 4, 5)
            # while shards 2 and 4 (initially pre-filled in active_downloading) stay at 0 bytes.
            active_idxs = (0, 2, 4, 5)
            half = 64 * 1024
            item_reps = {
                self._entries[idx][0]: FakeItemReport(
                    half, self._entries[idx][2], self._entries[idx][3]
                )
                for idx in active_idxs
            }
            self._cb(
                FakeGroupReport(half * 4, total_sz, half * 4, total_sz),
                item_reps,
            )
            mid_seen.set()
            assert release_finish.wait(timeout=5.0)

            for uid, fh, dest, _sz, ev in self._entries:
                Path(dest).write_bytes(payloads[fh])
                ev.set()
            self._cb(
                FakeGroupReport(total_sz, total_sz, total_sz, total_sz),
                {
                    e[0]: FakeItemReport(e[3], e[2], e[3])
                    for e in self._entries
                },
            )

        def abort(self):
            release_finish.set()
            for *_, ev in self._entries:
                ev.set()

    class FakeCfg:
        def with_config(self, *_a):
            return self

    class FakeSess:
        def __init__(self, config=None):
            pass

        def new_file_download_group(self, **kw):
            return FakeGroup(**kw)

    class FakeInfo:
        def __init__(self, h, sz):
            self.hash = h
            self.file_size = sz

    fake_xet = types.SimpleNamespace(
        XetConfig=FakeCfg, XetSession=FakeSess, XetFileInfo=FakeInfo
    )

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            idx = int(self.path.strip("/"))
            self.send_response(302)
            self.send_header("X-Xet-Hash", hashes[idx])
            self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
            self.send_header("Location", self.path)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_import_hf_xet", lambda: fake_xet)
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _s, _r, _h: ColabOneXetConnectionInfo(
                endpoint="https://cas.example.test",
                access_token="tok",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out = tmp_path / "out"
        out.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/{i}",
                headers={},
                partial=out / f"shard-{i + 1}.gguf.part",
                target=out / f"shard-{i + 1}.gguf",
                size=len(payloads[hashes[i]]),
                sha256=hashlib.sha256(payloads[hashes[i]]).hexdigest(),
                display_name=f"shard-{i + 1}.gguf",
                index=i + 1,
                file_count=7,
            )
            for i in range(7)
        ]
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(total_sz, 32)
        task.transfer.count = 7

        def _observer():
            if mid_seen.wait(timeout=5.0):
                snap = task.transfer.snapshot()
                observed["active_files"] = snap["active_files"]
                observed["active_filenames"] = list(snap["active_filenames"])
            release_finish.set()

        obs = threading.Thread(target=_observer, daemon=True)
        obs.start()
        download_files_parallel(
            items,
            task,
            threads=32,
            max_concurrent_files=4,
            chunk=64 * 1024,
            enable_xet=True,
        )
        obs.join(timeout=5.0)

        assert observed["active_files"] == 4
        assert observed["active_filenames"] == [
            "shard-1.gguf",
            "shard-3.gguf",
            "shard-5.gguf",
            "shard-6.gguf",
        ]
        for i in range(7):
            assert (out / f"shard-{i + 1}.gguf").read_bytes() == payloads[hashes[i]]
    finally:
        release_finish.set()
        srv.shutdown()
        th.join()
        srv.server_close()


def test_transfer_disk_flush_continuity_and_idle_zero(monkeypatch):
    """During a network-ahead disk flush pause, speed_bps must smoothly reflect disk flush
    throughput without inflating received, and still return 0 once both wire and disk stall."""
    from server import download as dl_mod

    clock = [100.0]
    monkeypatch.setattr(dl_mod.time, "monotonic", lambda: clock[0])

    tr = ColabOneTransfer(total=10 * 1024**3, threads=32)
    tr.phase = "downloading"
    tr.active = 32
    tr.start_transfer_window()

    # Burst 1 GiB over wire at t=101s.
    clock[0] = 101.0
    tr.wire(1024**3)
    tr.downloaded = 1024**3
    snap1 = tr.snapshot()
    assert snap1["speed_bps"] > 500 * 1024**2

    # Wire pauses for 6 seconds (>5s window) while disk continues flushing 200 MiB/s.
    for sec in range(2, 8):
        clock[0] = 100.0 + sec
        tr.record_disk_flush(200 * 1024**2)

    snap_flush = tr.snapshot()
    assert tr.received == 1024**3
    assert snap_flush["speed_bps"] > 100 * 1024**2
    assert snap_flush["eta_seconds"] is not None

    # Once both wire and disk stall for >= 5s, speed must drop back to 0 and ETA to None.
    clock[0] = 113.0
    snap_idle = tr.snapshot()
    assert snap_idle["speed_bps"] == 0
    assert snap_idle["eta_seconds"] is None


def test_xet_poll_hook_refreshes_progress_when_callback_lags(tmp_path, monkeypatch):
    """If hf_xet's callback thread stalls behind disk I/O, ColabOneTransfer.snapshot() must
    poll fgrp.progress() lock-free so downloaded_bytes and speed_bps keep advancing."""
    import types
    from pathlib import Path
    from server import download as dl_mod
    from server.download import (
        ColabOneDownloadItem,
        ColabOneXetConnectionInfo,
        download_files_parallel,
    )

    payload = bytes((i * 29 + 5) % 256 for i in range(512 * 1024))
    file_hash = "f" * 64
    total_sz = len(payload)

    class FakeGroupReport:
        def __init__(self, done: int, total: int, xfer_done: int, xfer_total: int):
            self.total_bytes_completed = done
            self.total_bytes = total
            self.total_transfer_bytes_completed = xfer_done
            self.total_transfer_bytes = xfer_total

    ready_for_poll = threading.Event()
    release_finish = threading.Event()
    poll_count = [0]
    polled_snap: dict[str, float | int] = {}

    class FakeHandle:
        def __init__(self, uid: str, done_evt: threading.Event):
            self._uid = uid
            self._done = done_evt

        def task_id(self) -> str:
            return self._uid

        def result(self):
            self._done.wait(timeout=5.0)
            return None

    class FakeGroup:
        def __init__(self, progress_callback=None, **_kwargs):
            self._cb = progress_callback
            self._entries: list[tuple[str, str, str, int, threading.Event]] = []
            self._live_xfer = 0
            self._live_done = 0

        def start_download_file(self, info, dest_path: str):
            uid = f"UniqueId({len(self._entries) + 1})"
            ev = threading.Event()
            self._entries.append((uid, info.hash, dest_path, info.file_size, ev))
            return FakeHandle(uid, ev)

        def progress(self):
            poll_count[0] += 1
            return FakeGroupReport(
                self._live_done, total_sz, self._live_xfer, total_sz
            )

        def wait_to_finish(self):
            # Advance Rust-side counters WITHOUT firing progress_callback.
            self._live_xfer = 256 * 1024
            self._live_done = 128 * 1024
            ready_for_poll.set()
            assert release_finish.wait(timeout=5.0)
            for _uid, _fh, dest, _sz, ev in self._entries:
                Path(dest).write_bytes(payload)
                ev.set()

        def abort(self):
            release_finish.set()
            for *_, ev in self._entries:
                ev.set()

    class FakeCfg:
        def with_config(self, *_a):
            return self

    class FakeSess:
        def __init__(self, config=None):
            pass

        def new_file_download_group(self, **kw):
            return FakeGroup(**kw)

    class FakeInfo:
        def __init__(self, h, sz):
            self.hash = h
            self.file_size = sz

    fake_xet = types.SimpleNamespace(
        XetConfig=FakeCfg, XetSession=FakeSess, XetFileInfo=FakeInfo
    )

    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(302)
            self.send_header("X-Xet-Hash", file_hash)
            self.send_header("Link", '</api/xet-read-token>; rel="xet-auth"')
            self.send_header("Location", self.path)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), HubHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(dl_mod, "_import_hf_xet", lambda: fake_xet)
        monkeypatch.setattr(dl_mod, "_has_xet_incompatible_env", lambda env=None: False)
        monkeypatch.setattr(dl_mod, "_XET_POLL_STALE_SECONDS", 0.0)
        monkeypatch.setattr(dl_mod, "_XET_POLL_MIN_INTERVAL_SECONDS", 0.0)
        monkeypatch.setattr(
            dl_mod,
            "_fetch_xet_connection_info",
            lambda _s, _r, _h: ColabOneXetConnectionInfo(
                endpoint="https://cas.example.test",
                access_token="tok",
                expiration_unix_epoch=int(time.time()) + 3600,
            ),
        )
        out = tmp_path / "out"
        out.mkdir()
        item = ColabOneDownloadItem(
            url=f"http://127.0.0.1:{srv.server_port}/a",
            headers={},
            partial=out / "a.part",
            target=out / "a",
            size=total_sz,
            sha256=hashlib.sha256(payload).hexdigest(),
            display_name="a.gguf",
            index=1,
            file_count=1,
        )
        task = ColabOneTask("download")
        task.transfer = ColabOneTransfer(total_sz, 16)
        task.transfer.count = 1

        def _observer():
            if ready_for_poll.wait(timeout=5.0):
                # Call task.snapshot() to verify transfer.poll() runs before task.lock
                # so task.progress and download.downloaded_bytes are consistent together.
                task_snap = task.snapshot()
                dl_snap = task_snap["download"]
                polled_snap["downloaded_bytes"] = dl_snap["downloaded_bytes"]
                polled_snap["speed_bps"] = dl_snap["speed_bps"]
                polled_snap["progress"] = task_snap["progress"]
            release_finish.set()

        obs = threading.Thread(target=_observer, daemon=True)
        obs.start()
        download_files_parallel(
            [item],
            task,
            threads=16,
            max_concurrent_files=1,
            chunk=128 * 1024,
            enable_xet=True,
        )
        obs.join(timeout=5.0)

        assert poll_count[0] >= 1
        assert polled_snap["downloaded_bytes"] == 256 * 1024
        assert abs(float(polled_snap["progress"]) - 0.5) < 1e-6
        assert float(polled_snap["speed_bps"]) > 0
        assert task.transfer._poll_hook is None
        assert (out / "a").read_bytes() == payload
    finally:
        release_finish.set()
        srv.shutdown()
        th.join()
        srv.server_close()


def test_single_stream_http_retry_discards_sparse_xet_partial_with_range_metadata(
    tmp_path,
):
    """A <= chunk sparse .part file left by an interrupted Xet write (with .ranges.json)
    must be wiped and re-downloaded from offset 0 on HTTP retry, even when sha256 is empty."""
    from server.download import (
        ColabOneDownloadItem,
        download_files_parallel,
        metadata_path,
    )

    cfg_payload = b'{"vocab_size": 32000, "model_type": "qwen3"}' * 64
    weight_payload = bytes((i * 17 + 3) % 256 for i in range(4096))
    payloads = {"/config.json": cfg_payload, "/drafter.bin": weight_payload}
    seen_ranges: dict[str, list[str | None]] = {"/config.json": [], "/drafter.bin": []}

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            data = payloads[self.path]
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()

        def do_GET(self):
            data = payloads[self.path]
            rng = self.headers.get("Range")
            seen_ranges[self.path].append(rng)
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        out = tmp_path / "out"
        out.mkdir()
        items = [
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/config.json",
                headers={},
                partial=out / "config.json.part",
                target=out / "config.json",
                size=len(cfg_payload),
                sha256="",  # config file without sha256
                display_name="config.json",
                index=1,
                file_count=2,
            ),
            ColabOneDownloadItem(
                url=f"http://127.0.0.1:{srv.server_port}/drafter.bin",
                headers={},
                partial=out / "drafter.bin.part",
                target=out / "drafter.bin",
                size=len(weight_payload),
                sha256=hashlib.sha256(weight_payload).hexdigest(),
                display_name="drafter.bin",
                index=2,
                file_count=2,
            ),
        ]
        # Plant full-length zero-filled sparse partials + empty Xet .ranges.json journals.
        for item in items:
            item.partial.write_bytes(b"\x00" * item.size)
            metadata_path(item.partial).write_text(
                json.dumps(
                    {"size": item.size, "sha256": item.sha256, "chunk": 64 * 1024 * 1024, "completed": []}
                ),
                encoding="utf-8",
            )

        task = ColabOneTask("download")
        total = len(cfg_payload) + len(weight_payload)
        task.transfer = ColabOneTransfer(total, 4)
        task.transfer.count = 2
        download_files_parallel(
            items,
            task,
            threads=4,
            max_concurrent_files=2,
            chunk=64 * 1024 * 1024,
            enable_xet=False,
        )

        assert (out / "config.json").read_bytes() == cfg_payload
        assert (out / "drafter.bin").read_bytes() == weight_payload
        assert seen_ranges["/config.json"] == [None]
        assert seen_ranges["/drafter.bin"] == [None]
        for item in items:
            assert not metadata_path(item.partial).exists()
    finally:
        srv.shutdown()
        th.join()
        srv.server_close()
