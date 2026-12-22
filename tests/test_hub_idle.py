from unittest.mock import Mock
import pytest
import requests
from fastapi.testclient import TestClient
from common.hub import (
    classify_auxiliary_gguf,
    collect_safetensors_checkpoint_files,
    extract_quantization,
    is_auxiliary_gguf,
    model_files,
    parse_collection_query,
    search_models,
)
from server.app import create_colabone_app
from server.runtime import ColabOneTask, ColabOneConflictError


def reply(value, links=None, code=200):
    return Mock(status_code=code, json=lambda: value, links=links or {})


def test_hub_search_passes_filters_and_keeps_only_trusted_pagination():
    http = Mock()
    http.get.return_value = reply(
        [{"id": "org/model", "downloads": 123}],
        {"next": {"url": "https://huggingface.co/api/models?cursor=next"}},
    )
    result = search_models("Qwen", "updated", session=http)
    assert result["models"][0]["repo"] == "org/model"
    assert result["next_cursor"] == "next"
    assert http.get.call_args.kwargs["params"]["filter"] == "gguf"
    assert http.get.call_args.kwargs["params"]["sort"] == "lastModified"
    http.get.return_value.links = {
        "next": {"url": "https://attacker.invalid/api/models?cursor=no"}
    }
    assert not search_models(session=http)["next_cursor"]
    with pytest.raises(ValueError):
        search_models(sort="arbitrary")
    assert all("/resolve/" not in c.args[0] for c in http.get.call_args_list)


def test_hub_groups_complete_shards_and_disables_missing_hashes():
    http = Mock()
    http.get.return_value = reply(
        {
            "sha": "a" * 40,
            "siblings": [
                {
                    "rfilename": f"model-Q4_K_M-{i:05d}-of-00002.gguf",
                    "lfs": {"size": 10, "sha256": "b" * 64},
                }
                for i in (1, 2)
            ]
            + [{"rfilename": "mmproj-f16.gguf"}, {"rfilename": "model-Q8_0.gguf"}],
        }
    )
    result = model_files("org/model", session=http)
    grouped = next(f for f in result["files"] if f["shards"] == 2)
    assert grouped["size"] == 20 and grouped["supported"]
    assert grouped["quantization"] == "Q4_K_M"
    assert len(result["files"]) == 2
    assert not next(f for f in result["files"] if f["shards"] == 1)["supported"]


def test_hub_filters_imatrix_and_extracts_modern_quantizations():
    http = Mock()
    http.get.return_value = reply(
        {
            "sha": "b" * 40,
            "pipeline_tag": "text-generation",
            "siblings": [
                {
                    "rfilename": "unsloth-UD-Q4_K_XL-V2/imatrix_micro3.gguf",
                    "lfs": {"size": 1_160_000_000, "sha256": "1" * 64},
                },
                {
                    "rfilename": "unsloth-UD-Q4_K_XL-V2/Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00002.gguf",
                    "lfs": {"size": 40_000_000_000, "sha256": "2" * 64},
                },
                {
                    "rfilename": "unsloth-UD-Q4_K_XL-V2/Qwen3.8-Flash-Next-UD-Q4_K_XL-00002-of-00002.gguf",
                    "lfs": {"size": 30_000_000_000, "sha256": "3" * 64},
                },
                {
                    "rfilename": "Llama-3-8B-imatrix-Q4_K_M.gguf",
                    "lfs": {"size": 4_900_000_000, "sha256": "4" * 64},
                },
                {
                    "rfilename": "mmproj-model-f16.gguf",
                    "lfs": {"size": 800_000_000, "sha256": "5" * 64},
                },
                {
                    "rfilename": "adapter-lora.gguf",
                    "lfs": {"size": 200_000_000, "sha256": "6" * 64},
                },
                {
                    "rfilename": "Q4/model.gguf",
                    "lfs": {"size": 5_000_000_000, "sha256": "7" * 64},
                },
            ],
        }
    )
    result = model_files("huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF", session=http)
    names = [f["filename"] for f in result["files"]]
    assert "unsloth-UD-Q4_K_XL-V2/imatrix_micro3.gguf" not in names
    assert "mmproj-model-f16.gguf" not in names
    assert "adapter-lora.gguf" not in names
    assert "Llama-3-8B-imatrix-Q4_K_M.gguf" in names
    quants = {f["filename"]: f["quantization"] for f in result["files"]}
    assert quants["unsloth-UD-Q4_K_XL-V2/Qwen3.8-Flash-Next-UD-Q4_K_XL-00001-of-00002.gguf"] == "UD-Q4_K_XL"
    assert quants["Llama-3-8B-imatrix-Q4_K_M.gguf"] == "Q4_K_M"
    assert quants["Q4/model.gguf"] == "Q4"
    assert result["modality"] == "text"
    assert result["comfy_only"] is False
    assert result["family"] == "Qwen"


def test_hub_search_modality_and_family_filtering():
    def fake_get(_url, params=None, headers=None, timeout=20):
        pt = (params or {}).get("pipeline_tag", "")
        cur = (params or {}).get("cursor", "")
        if pt == "text-to-image":
            return reply(
                [{"id": "city96/FLUX.1-dev-gguf", "downloads": 9000, "pipeline_tag": "text-to-image"}],
                {"next": {"url": "https://huggingface.co/api/models?cursor=img-p2"}},
            )
        if pt == "image-to-image":
            return reply(
                [{"id": "unsloth/FLUX.2-klein-4B-GGUF", "downloads": 512000, "pipeline_tag": "image-to-image"}],
            )
        if pt == "text-to-video":
            if cur == "vid-t2v-p2":
                return reply(
                    [{"id": "city96/Wan2.1-T2V-14B-gguf", "downloads": 38000, "pipeline_tag": "text-to-video"}],
                )
            return reply(
                [{"id": "QuantStack/Wan2.2-T2V-A14B-GGUF", "downloads": 752000, "pipeline_tag": "text-to-video"}],
                {"next": {"url": "https://huggingface.co/api/models?cursor=vid-t2v-p2"}},
            )
        if pt == "image-to-video":
            return reply(
                [
                    {"id": "QuantStack/Wan2.2-I2V-A14B-GGUF", "downloads": 1269000, "pipeline_tag": "image-to-video"},
                    {"id": "QuantStack/Wan2.2-T2V-A14B-GGUF", "downloads": 752000, "pipeline_tag": "image-to-video"},
                ]
            )
        if pt == "image-text-to-video":
            if cur == "vid-it2v-p2":
                return reply(
                    [{"id": "Abiray/MiniMax-H3-Pruned-GGUF", "downloads": 925000, "pipeline_tag": "image-text-to-video"}],
                )
            return reply(
                [{"id": "unsloth/MiniMax-H3-GGUF", "downloads": 3563000, "pipeline_tag": "image-text-to-video"}],
                {"next": {"url": "https://huggingface.co/api/models?cursor=vid-it2v-p2"}},
            )
        if pt == "video-to-video":
            return reply(
                [{"id": "AInVFX/SeedVR2_comfyUI", "downloads": 211000, "pipeline_tag": "video-to-video"}],
            )
        return reply(
            [
                {"id": "unsloth/Qwen3-32B-GGUF", "downloads": 5000, "pipeline_tag": "text-generation"},
                {"id": "city96/FLUX.1-dev-gguf", "downloads": 9000, "pipeline_tag": "text-to-image"},
                {"id": "city96/Wan2.1-T2V-14B-gguf", "downloads": 7000, "pipeline_tag": "text-to-video"},
                {"id": "unsloth/MiniMax-H3-GGUF", "downloads": 3563000, "pipeline_tag": "image-text-to-video"},
                {"id": "Hearthscale/MiniMax-H3-Image-GGUF", "downloads": 677000, "pipeline_tag": "text-to-image"},
                {"id": "org/bge-m3-gguf", "downloads": 3000, "pipeline_tag": "feature-extraction"},
            ]
        )

    http = Mock()
    http.get.side_effect = fake_get

    text_res = search_models(query="32B", modality="text", family="Qwen", session=http)
    assert http.get.call_args.kwargs["params"]["search"] == "Qwen 32B"
    assert [m["repo"] for m in text_res["models"]] == ["unsloth/Qwen3-32B-GGUF"]
    assert text_res["models"][0]["family"] == "Qwen"
    assert text_res["models"][0]["params"] == "32B"
    assert text_res["models"][0]["comfy_only"] is False

    http.get.reset_mock()
    img_res = search_models(modality="image", family="FLUX", session=http)
    img_tags = {c.kwargs["params"]["pipeline_tag"] for c in http.get.call_args_list}
    assert img_tags == {"text-to-image", "image-to-image"}
    assert [m["repo"] for m in img_res["models"]] == [
        "unsloth/FLUX.2-klein-4B-GGUF",
        "city96/FLUX.1-dev-gguf",
    ]
    assert all(m["modality"] == "image" and m["comfy_only"] for m in img_res["models"])

    http.get.reset_mock()
    vid_res = search_models(modality="video", session=http)
    vid_tags = {c.kwargs["params"]["pipeline_tag"] for c in http.get.call_args_list}
    assert vid_tags == {
        "text-to-video",
        "image-to-video",
        "image-text-to-video",
        "video-to-video",
    }
    assert [m["repo"] for m in vid_res["models"]] == [
        "unsloth/MiniMax-H3-GGUF",
        "QuantStack/Wan2.2-I2V-A14B-GGUF",
        "QuantStack/Wan2.2-T2V-A14B-GGUF",
        "AInVFX/SeedVR2_comfyUI",
    ]
    assert vid_res["models"][0]["family"] == "MiniMax-H3"
    assert vid_res["next_cursor"].startswith("c1:")
    assert all(m["modality"] == "video" and m["comfy_only"] for m in vid_res["models"])

    vid_p2 = search_models(modality="video", cursor=vid_res["next_cursor"], session=http)
    assert [m["repo"] for m in vid_p2["models"]] == [
        "Abiray/MiniMax-H3-Pruned-GGUF",
        "city96/Wan2.1-T2V-14B-gguf",
    ]
    assert vid_p2["next_cursor"] == ""

    with pytest.raises(ValueError):
        search_models(modality="video", cursor="c1:!!!", session=http)
    with pytest.raises(ValueError):
        search_models(modality="video", cursor="c1:e30=", session=http)
    with pytest.raises(ValueError):
        search_models(modality="text", cursor=vid_res["next_cursor"], session=http)

    # Updated sorting parses mixed RFC3339 fractional/offset timestamps identically to Go.
    def fake_updated(_url, params=None, headers=None, timeout=20):
        pt = (params or {}).get("pipeline_tag", "")
        if pt == "text-to-image":
            return reply(
                [
                    {"id": "org/b", "downloads": 10, "lastModified": "2026-11-20T12:00:00Z", "pipeline_tag": "text-to-image"},
                    {"id": "org/d", "downloads": 999, "lastModified": "", "pipeline_tag": "text-to-image"},
                ]
            )
        return reply(
            [
                {"id": "org/a", "downloads": 10, "lastModified": "2026-11-20T12:00:00+00:00", "pipeline_tag": "image-to-image"},
                {"id": "org/c", "downloads": 5, "lastModified": "2026-11-20T12:00:00.500Z", "pipeline_tag": "image-to-image"},
            ]
        )

    http_upd = Mock()
    http_upd.get.side_effect = fake_updated
    upd_res = search_models(modality="image", sort="updated", session=http_upd)
    assert [m["repo"] for m in upd_res["models"]] == ["org/c", "org/a", "org/b", "org/d"]

    # Partial transient failure on page 2 preserves the failed pipeline's cursor for retry.
    it2v_attempts = {"n": 0}

    def fake_partial(_url, params=None, headers=None, timeout=20):
        pt = (params or {}).get("pipeline_tag", "")
        cur = (params or {}).get("cursor", "")
        if pt == "image-text-to-video" and cur == "vid-it2v-p2":
            it2v_attempts["n"] += 1
            if it2v_attempts["n"] == 1:
                bad = reply({}, code=502)
                bad.raise_for_status.side_effect = requests.HTTPError("502")
                return bad
            return reply(
                [{"id": "Abiray/MiniMax-H3-Pruned-GGUF", "downloads": 925000, "pipeline_tag": "image-text-to-video"}]
            )
        if pt == "text-to-video" and cur == "vid-t2v-p2":
            return reply(
                [{"id": "city96/Wan2.1-T2V-14B-gguf", "downloads": 38000, "pipeline_tag": "text-to-video"}]
            )
        return reply([])

    http_partial = Mock()
    http_partial.get.side_effect = fake_partial
    partial_p2 = search_models(modality="video", cursor=vid_res["next_cursor"], session=http_partial)
    assert [m["repo"] for m in partial_p2["models"]] == ["city96/Wan2.1-T2V-14B-gguf"]
    assert partial_p2["next_cursor"].startswith("c1:")
    retry_p3 = search_models(modality="video", cursor=partial_p2["next_cursor"], session=http_partial)
    assert [m["repo"] for m in retry_p3["models"]] == ["Abiray/MiniMax-H3-Pruned-GGUF"]
    assert retry_p3["next_cursor"] == ""

    all_res = search_models(modality="all", session=http)
    by_repo = {m["repo"]: m for m in all_res["models"]}
    assert by_repo["unsloth/Qwen3-32B-GGUF"]["modality"] == "text"
    assert by_repo["city96/FLUX.1-dev-gguf"]["modality"] == "image"
    assert by_repo["city96/FLUX.1-dev-gguf"]["comfy_only"] is True
    assert by_repo["Hearthscale/MiniMax-H3-Image-GGUF"]["modality"] == "image"
    assert by_repo["city96/Wan2.1-T2V-14B-gguf"]["modality"] == "video"
    assert by_repo["unsloth/MiniMax-H3-GGUF"]["modality"] == "video"
    assert by_repo["unsloth/MiniMax-H3-GGUF"]["family"] == "MiniMax-H3"
    assert by_repo["city96/Wan2.1-T2V-14B-gguf"]["comfy_only"] is True

    with pytest.raises(ValueError):
        search_models(modality="audio", session=http)


def test_hub_gated_error_is_actionable_without_leaking_token():
    http = Mock()
    http.get.return_value = reply({}, code=403)
    with pytest.raises(RuntimeError, match="Token") as error:
        search_models(token="secret-token", session=http)
    assert "secret-token" not in str(error.value)


def test_hub_collection_search_and_auxiliary_gguf_parity():
    assert parse_collection_query(
        "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound"
    ) == ("nokeepai", "qwen4-35b-a3b-unbound")
    assert parse_collection_query(
        "https://hf.co/collections/nokeepai/qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64/"
    ) == ("nokeepai", "qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64")
    assert parse_collection_query("collections/nokeepai/qwen4-35b-a3b-unbound") == (
        "nokeepai",
        "qwen4-35b-a3b-unbound",
    )
    assert parse_collection_query("https://huggingface.co/collections/nokeepai") is None
    assert parse_collection_query("https://evil.example/collections/a/b") is None
    assert parse_collection_query("collections/nokeepai/..") is None

    assert is_auxiliary_gguf("MTP/mtp-Qwen4-35B-A3B-Unbound-Q8_0.gguf")
    assert is_auxiliary_gguf("MTP/dflash-Qwen4-35B-A3B-Q4_K_M.gguf")
    assert is_auxiliary_gguf("Qwen4-35B-A3B-PLE-Q4.gguf")
    assert not is_auxiliary_gguf("Q4_K_M/Qwen4-35B-A3B-Unbound-Q4_K_M-00001-of-00002.gguf")
    assert not is_auxiliary_gguf("SimpleModel-Q4_K_M.gguf")

    http = Mock()
    http.get.return_value = reply(
        {
            "slug": "nokeepai/qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64",
            "title": "Qwen4-35B-A3B-Unbound",
            "description": "Uncensored Qwen4-35B-A3B collection",
            "owner": {"name": "nokeepai"},
            "items": [
                {
                    "type": "model",
                    "repoType": "model",
                    "id": "nokeepai/Qwen4-35B-A3B-Unbound",
                    "downloads": 977,
                    "likes": 62,
                    "pipeline_tag": "text-generation",
                },
                {
                    "type": "model",
                    "repoType": "model",
                    "id": "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
                    "downloads": 174043,
                    "likes": 300,
                    "pipeline_tag": "image-text-to-text",
                },
                {
                    "type": "dataset",
                    "repoType": "dataset",
                    "id": "nokeepai/some-dataset",
                    "downloads": 999999,
                },
            ],
        }
    )
    res = search_models(
        query="https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
        modality="image",
        family="DeepSeek",
        token="hf_secret",
        session=http,
    )
    assert http.get.call_args.args[0] == (
        "https://huggingface.co/api/collections/nokeepai/qwen4-35b-a3b-unbound"
    )
    assert res["next_cursor"] == ""
    assert res["collection"]["title"] == "Qwen4-35B-A3B-Unbound"
    assert res["collection"]["total_items"] == 2
    assert [m["repo"] for m in res["models"]] == [
        "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
        "nokeepai/Qwen4-35B-A3B-Unbound",
    ]

    http_404 = Mock()
    http_404.get.return_value = reply({}, code=404)
    with pytest.raises(RuntimeError, match="合集"):
        search_models(
            query="https://hf.co/collections/nokeepai/missing",
            session=http_404,
        )


def test_idle_grace_countdown_activity_and_polling(runtime, monkeypatch):
    assert runtime.idle_minutes == 30
    runtime.last_active = 100
    assert runtime.idle_status(100)["remaining_seconds"] == 1800
    watching = runtime.idle_status(1839)
    assert watching["phase"] == "watching"
    assert watching["remaining_seconds"] == 61
    countdown = runtime.idle_status(1840)
    assert countdown["phase"] == "countdown"
    assert countdown["remaining_seconds"] == 60
    assert not runtime.claim_auto_release(1899)
    monkeypatch.setattr("server.runtime.time.time", lambda: 300)
    # Read-only polling must not reset activity.
    monkeypatch.setattr(
        runtime,
        "gpu_info",
        lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 512},
    )
    runtime.status()
    runtime.list_models()
    runtime.comfy.store.list_workflows()
    runtime.comfy.store.list_outputs()
    assert runtime.last_active == 100
    runtime.touch()
    assert runtime.idle_status(300)["remaining_seconds"] == 1800

    token = "test-control-token-at-least-32-chars"
    headers = {"Authorization": "Bearer " + token}
    with TestClient(create_colabone_app(runtime, token)) as client:
        for minutes, expected in ((45, 2700), (60, 3600), (120, 7200)):
            resp = client.post(
                "/api/v1/configure",
                json={"idle_minutes": minutes},
                headers=headers,
            )
            assert resp.status_code == 200
            assert runtime.idle_minutes == minutes
            assert runtime.idle_status(300)["remaining_seconds"] == expected
        assert (
            client.post(
                "/api/v1/configure",
                json={"idle_minutes": 30},
                headers=headers,
            ).status_code
            == 200
        )

    assert runtime.idle_status(300)["remaining_seconds"] == 1800
    assert runtime.claim_auto_release(2100)
    with pytest.raises(ColabOneConflictError):
        runtime.touch()


def test_active_tasks_and_authorization_lease_protect_idle_but_not_budget(
    runtime, monkeypatch
):
    runtime.last_active = 0
    task = ColabOneTask("download")
    runtime.tasks[task.id] = task
    assert runtime.idle_status(2000)["phase"] == "active"
    assert not runtime.claim_auto_release(2000)
    task.state = "completed"
    monkeypatch.setattr("server.runtime.time.time", lambda: 500)
    runtime.touch(330)
    assert not runtime.claim_auto_release(800)
    runtime.deadline = 790
    assert runtime.claim_auto_release(800)


def test_release_modes_never_and_cu_limit_and_prepare_release_auto(tmp_path, monkeypatch):
    import json
    from server.runtime import ColabOneRuntime

    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "presets.json").write_text("[]", encoding="utf-8")
    (catalog / "engine.json").write_text('{"tag":"test","assets":[]}', encoding="utf-8")
    (catalog / "comfyui.json").write_text(
        '{"repo":"https://github.com/Comfy-Org/ComfyUI.git","tag":"test","commit":"' + "a" * 40 + '","port":8188,"proxy_port":8189,"templates":[]}',
        encoding="utf-8",
    )
    cfg_path = tmp_path / "remote_config.json"
    token = "test-control-token-at-least-32-chars"
    cfg_path.write_text(
        json.dumps({"root": str(tmp_path / "vm"), "token": token, "idle_minutes": 30}),
        encoding="utf-8",
    )
    monkeypatch.setenv("COLABONE_REMOTE_CONFIG", str(cfg_path))

    rt = ColabOneRuntime(tmp_path / "vm", catalog)
    rt.last_active = 100
    monkeypatch.setattr(rt, "gpu_info", lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 0})
    headers = {"Authorization": "Bearer " + token}

    with TestClient(create_colabone_app(rt, token)) as client:
        # 1. Never auto-release disables idle countdown and persists into COLABONE_REMOTE_CONFIG.
        resp = client.post(
            "/api/v1/configure",
            json={"idle_minutes": 0, "release_mode": "never", "deadline": 0},
            headers=headers,
        )
        assert resp.status_code == 200
        assert rt.release_mode == "never"
        assert rt.idle_minutes == 0
        st = client.get("/api/v1/status", headers=headers).json()
        assert st["release_mode"] == "never"
        assert st["idle_minutes"] == 0
        assert st["idle"]["phase"] == "disabled"
        assert st["idle"]["remaining_seconds"] == 0
        assert not rt.claim_auto_release(999999)

        saved_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert saved_cfg["release_mode"] == "never"
        assert saved_cfg["idle_minutes"] == 0

        # 2. CU limit mode disables idle countdown while preserving failsafe deadline release.
        resp2 = client.post(
            "/api/v1/configure",
            json={"idle_minutes": 0, "release_mode": "cu_limit", "deadline": 2500},
            headers=headers,
        )
        assert resp2.status_code == 200
        assert resp2.json()["guard_config_persisted"] is True
        assert resp2.json()["server_time"] > 0
        assert rt.release_mode == "cu_limit"
        assert rt.idle_status(2400)["phase"] == "disabled"
        assert not rt.claim_auto_release(2400)
        assert rt.claim_auto_release(2500)
        rt.auto_releasing = False

        # 3. Switching back to idle minutes restores idle mode cleanly.
        resp3 = client.post(
            "/api/v1/configure",
            json={"idle_minutes": 45, "deadline": 0},
            headers=headers,
        )
        assert resp3.status_code == 200
        assert rt.release_mode == "idle"
        assert rt.idle_minutes == 45
        assert rt.idle_status(rt.last_active + 10)["phase"] == "watching"

        # 4. POST /api/v1/prepare-release?auto=1 passes auto=True.
        seen_auto = []
        orig_prep = rt.prepare_release

        def spy_prepare_release(auto: bool = False):
            seen_auto.append(auto)
            return orig_prep(auto=auto)

        monkeypatch.setattr(rt, "prepare_release", spy_prepare_release)
        assert client.post("/api/v1/prepare-release?auto=1", headers=headers).status_code == 200
        assert client.post("/api/v1/prepare-release", headers=headers).status_code == 200
        assert seen_auto == [True, False]


def test_activity_endpoint_requires_auth_and_validates_lease(runtime):
    token = "test-control-token-at-least-32-chars"
    with TestClient(create_colabone_app(runtime, token)) as client:
        assert client.post("/api/v1/activity", json={}).status_code == 401
        assert (
            client.post(
                "/api/v1/activity",
                json={"hold_seconds": 9999},
                headers={"Authorization": "Bearer " + token},
            ).status_code
            == 422
        )
        response = client.post(
            "/api/v1/activity", json={}, headers={"Authorization": "Bearer " + token}
        )
        assert response.json()["remaining_seconds"] > 1799


def test_auto_release_retries_and_posts_to_owned_runtime_without_client(
    runtime, monkeypatch
):
    import threading
    import requests

    runtime.last_active = 0
    monkeypatch.setattr("server.runtime.time.time", lambda: 2000)
    monkeypatch.setenv("TBE_RUNTIME_ADDR", "owned.invalid")
    finished = threading.Event()
    runtime.stopping = Mock()
    runtime.stopping.wait.side_effect = [False, False, True]
    runtime.http = Mock()

    def release(*args, **kwargs):
        if runtime.http.post.call_count == 1:
            raise requests.ConnectionError("temporary")
        finished.set()
        return Mock()

    runtime.http.post.side_effect = release
    runtime.start_background()
    assert finished.wait(2)
    assert runtime.http.post.call_count == 2
    assert all(
        c.args[0] == "http://owned.invalid/unassign"
        for c in runtime.http.post.call_args_list
    )
    assert runtime.quiescing


def test_hub_model_files_filters_companions_dedups_mirrors_and_compound_quants():
    rev = "a" * 40
    gib = 1024**3
    http = Mock()
    http.get.return_value = reply(
        {
            "sha": rev,
            "pipeline_tag": "text-generation",
            "siblings": [
                {"rfilename": "DeepSeek-V4.1-Flash-1214-DSpark.gguf", "lfs": {"size": 8 * gib, "sha256": "1" * 64}},
                {"rfilename": "mmproj-DeepSeek-V4.1-Flash-1214-BF16.gguf", "lfs": {"size": gib, "sha256": "2" * 64}},
                {"rfilename": "Q2_K-Fast/mmproj-DeepSeek-V4.1-Flash-1214-BF16.gguf", "lfs": {"size": gib, "sha256": "2" * 64}},
                {"rfilename": "lora/DeepSeek-V4.1-Uncensored-LoRA.gguf", "lfs": {"size": gib // 2, "sha256": "3" * 64}},
                {"rfilename": "DeepSeek-V4.1-lora-r2.gguf", "lfs": {"size": gib // 4, "sha256": "4" * 64}},
                {"rfilename": "patch-hotfix.gguf", "lfs": {"size": gib // 8, "sha256": "5" * 64}},
                {"rfilename": "engram/DeepSeek-V4.1-engram-IQ4_NL.gguf", "lfs": {"size": 103 * gib, "sha256": "6" * 64}},
                {"rfilename": "Qwen4-35B-A3B-PLE-Q4.gguf", "lfs": {"size": 11 * gib, "sha256": "7" * 64}},
                {"rfilename": "DeepSeek-V4.1-IQ2_XXS-Engram-Q3_K-00001-of-00003.gguf", "lfs": {"size": 1 * gib, "sha256": "a" * 64}},
                {"rfilename": "DeepSeek-V4.1-IQ2_XXS-Engram-Q3_K-00002-of-00003.gguf", "lfs": {"size": 79 * gib, "sha256": "b" * 64}},
                {"rfilename": "DeepSeek-V4.1-IQ2_XXS-Engram-Q3_K-00003-of-00003.gguf", "lfs": {"size": 128 * gib, "sha256": "c" * 64}},
                {"rfilename": "Qwen4-35B-A3B-Q6_K-BF16PLE.gguf", "lfs": {"size": 42 * gib, "sha256": "d" * 64}},
                {"rfilename": "Qwen4-35B-A3B-Q4_K_M-PLE-BF16.gguf", "lfs": {"size": 36 * gib, "sha256": "ab" * 32}},
                {"rfilename": "Model-MTP-Q4_K_M.gguf", "lfs": {"size": 20 * gib, "sha256": "e" * 64}},
                {"rfilename": "DeepSeek-V4.1-Q2_K-Fast-00001-of-00002.gguf", "lfs": {"size": 100 * gib, "sha256": "8" * 64}},
                {"rfilename": "DeepSeek-V4.1-Q2_K-Fast-00002-of-00002.gguf", "lfs": {"size": 182 * gib, "sha256": "9" * 64}},
                {"rfilename": "Q2_K-Fast/DeepSeek-V4.1-Q2_K-Fast-00001-of-00002.gguf", "lfs": {"size": 100 * gib, "sha256": "8" * 64}},
                {"rfilename": "Q2_K-Fast/DeepSeek-V4.1-Q2_K-Fast-00002-of-00002.gguf", "lfs": {"size": 182 * gib, "sha256": "9" * 64}},
            ],
        }
    )

    res = model_files("AtomicChat/DeepSeek-V4.1-Flash-1214-Uncensored-GSQ-RCO-GGUF", session=http)
    by_name = {f["filename"]: f for f in res["files"]}
    assert len(res["files"]) == 5
    assert by_name["DeepSeek-V4.1-IQ2_XXS-Engram-Q3_K-00001-of-00003.gguf"]["quantization"] == "IQ2_XXS"
    assert by_name["DeepSeek-V4.1-IQ2_XXS-Engram-Q3_K-00001-of-00003.gguf"]["shard_sizes"] == [1 * gib, 79 * gib, 128 * gib]
    assert by_name["Qwen4-35B-A3B-Q6_K-BF16PLE.gguf"]["quantization"] == "Q6_K"
    assert by_name["Qwen4-35B-A3B-Q4_K_M-PLE-BF16.gguf"]["quantization"] == "Q4_K_M"
    assert by_name["Model-MTP-Q4_K_M.gguf"]["quantization"] == "Q4_K_M"
    assert "DeepSeek-V4.1-Q2_K-Fast-00001-of-00002.gguf" in by_name
    assert "Q2_K-Fast/DeepSeek-V4.1-Q2_K-Fast-00001-of-00002.gguf" not in by_name

    comp_map = {c["kind"]: c["count"] for c in res.get("companions", [])}
    comp_sample = {c["kind"]: c["filename"] for c in res.get("companions", [])}
    assert comp_map == {"drafter": 1, "vision": 1, "lora": 2, "patch": 1, "table": 2}
    assert comp_sample["vision"] == "mmproj-DeepSeek-V4.1-Flash-1214-BF16.gguf"

    assert classify_auxiliary_gguf("DeepSeek-V4.1-Flash-1214-DSpark.gguf") == "drafter"
    assert classify_auxiliary_gguf("Qwen4-35B-A3B-PLE-Q4.gguf") == "table"
    assert classify_auxiliary_gguf("Qwen4-35B-A3B-Q4_K_M-PLE-BF16.gguf") == ""
    assert classify_auxiliary_gguf("Model-MTP-Q4_K_M.gguf") == ""
    assert classify_auxiliary_gguf(r"lora\DeepSeek-LoRA.gguf") == "lora"
    assert extract_quantization(r"UD-Q8_0\Model-Q4_K_M.gguf") == "Q4_K_M"
    assert extract_quantization("Model-Q4_K_M-Engram-Q3_K-PLE-BF16.gguf") == "Q4_K_M"
    assert extract_quantization("Model-Q6_K-NVFP4Engram.gguf") == "Q6_K"
    assert extract_quantization("DeepSeek-V4.1-IQ2_XS-Engram-Q2_K-00001-of-00007.gguf") == "IQ2_XS"

    st_weights, _ = collect_safetensors_checkpoint_files(
        {
            "config.json": {"rfilename": "config.json", "size": 256},
            "model-00001-of-00002.safetensors": {"rfilename": "model-00001-of-00002.safetensors", "size": 1000},
            "model-00002-of-00002.safetensors": {"rfilename": "model-00002-of-00002.safetensors", "size": 1000},
            "model-mtp.safetensors": {"rfilename": "model-mtp.safetensors", "size": 500},
            "dspark-draft.safetensors": {"rfilename": "dspark-draft.safetensors", "size": 500},
        }
    )
    assert st_weights == ["model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors"]


def test_configure_skips_unchanged_disk_write_and_avoids_fsync_stall(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    import common.files as files_mod
    import server.app as app_mod
    from server.runtime import ColabOneRuntime

    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "presets.json").write_text("[]", encoding="utf-8")
    (catalog / "engine.json").write_text('{"tag":"test","assets":[]}', encoding="utf-8")
    (catalog / "comfyui.json").write_text(
        '{"repo":"https://github.com/Comfy-Org/ComfyUI.git","tag":"test","commit":"' + "a" * 40 + '","port":8188,"proxy_port":8189,"templates":[]}',
        encoding="utf-8",
    )

    token = "test-control-token-at-least-32-chars"
    cfg_path = tmp_path / "colabone-boot.json"
    cfg_path.write_text(
        json.dumps(
            {
                "root": str(tmp_path / "vm"),
                "token": token,
                "idle_minutes": 0,
                "idle_countdown_seconds": 60,
                "deadline": 0,
                "release_mode": "never",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("COLABONE_REMOTE_CONFIG", str(cfg_path))

    fsync_calls = []
    real_fsync = files_mod.os.fsync
    monkeypatch.setattr(files_mod.os, "fsync", lambda fd: (fsync_calls.append(fd), real_fsync(fd))[1])

    write_calls = []
    real_atomic_json = app_mod.atomic_json

    def spy_atomic_json(path, data, *, sync=True):
        write_calls.append((Path(path), sync))
        return real_atomic_json(path, data, sync=sync)

    monkeypatch.setattr(app_mod, "atomic_json", spy_atomic_json)

    rt = ColabOneRuntime(tmp_path / "vm", catalog)
    monkeypatch.setattr(rt, "gpu_info", lambda: {"name": "Tesla T4", "total_mib": 15360, "used_mib": 0})
    headers = {"Authorization": "Bearer " + token}

    with TestClient(create_colabone_app(rt, token)) as client:
        # 1) Unchanged policy: zero disk writes and zero fsync calls, yet persisted=True.
        r1 = client.post(
            "/api/v1/configure",
            json={"idle_minutes": 0, "idle_countdown_seconds": 60, "release_mode": "never", "deadline": 0},
            headers=headers,
        )
        assert r1.status_code == 200
        assert r1.json()["guard_config_persisted"] is True
        assert write_calls == []
        assert fsync_calls == []

        # 2) Changed policy: atomic os.replace write with sync=False (no blocking fsync).
        r2 = client.post(
            "/api/v1/configure",
            json={"idle_minutes": 30, "idle_countdown_seconds": 90, "release_mode": "idle", "deadline": 0},
            headers=headers,
        )
        assert r2.status_code == 200
        assert r2.json()["guard_config_persisted"] is True
        assert write_calls == [(cfg_path, False)]
        assert fsync_calls == []
        persisted = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert persisted["idle_minutes"] == 30
        assert persisted["idle_countdown_seconds"] == 90
        assert persisted["release_mode"] == "idle"

        # 3) Repeating the same policy again skips disk write completely.
        r3 = client.post(
            "/api/v1/configure",
            json={"idle_minutes": 30, "idle_countdown_seconds": 90, "release_mode": "idle", "deadline": 0},
            headers=headers,
        )
        assert r3.status_code == 200
        assert r3.json()["guard_config_persisted"] is True
        assert len(write_calls) == 1

    # 4) Default atomic_json(..., sync=True) still fsyncs for durability-critical callers.
    files_mod.atomic_json(tmp_path / "durable.json", {"ok": True})
    assert len(fsync_calls) == 1
