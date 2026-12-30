package controller

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/migration"
)

func TestModelDeployMemoryPersistsAcrossRestartAndRedeploys(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	// Seed a ready G4 session + custom model + preset.
	_ = h.vault.Set("runtime_session_ids", []any{"ep-g4"})
	_ = h.vault.Set("runtime_session:ep-g4", map[string]any{
		"endpoint":    "ep-g4",
		"accelerator": "G4",
	})
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		return map[string]any{"id": "0123456789abcdef0123456789abcdef", "state": "running"}, nil
	}

	// Import a custom model first so it exists in customModels.
	res, err := h.ctrl.Command(ctx, "hub.install", map[string]any{
		"repo":     "unsloth/Qwen4-35B-A3B-GGUF",
		"filename": "Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf",
		"download": false,
	})
	if err != nil {
		t.Fatalf("hub.install save-only failed: %v", err)
	}
	customID := asString(asMap(res)["id"])
	if customID == "" {
		t.Fatalf("expected custom model id, got %#v", res)
	}
	// Save-only hub.install must NOT set last_model_deploy.
	if snap := h.ctrl.Snapshot(); snap["last_model_deploy"] != nil {
		t.Fatalf("save-only hub.install must not populate last_model_deploy, got %#v", snap["last_model_deploy"])
	}

	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-g4",
			"protocol":     7,
			"capabilities": []any{"public_api", "llm_multi_engine", "llm_multi_concurrency", "llm_strata_engine", "llm_seal3_kv"},
			"gpu": map[string]any{
				"name":      "NVIDIA RTX PRO 6000",
				"total_mib": 98304,
			},
		},
		"models": []map[string]any{
			{
				"id":         customID,
				"name":       "Qwen4-35B-A3B-GGUF",
				"downloaded": false,
				"files": []map[string]any{
					{"repo": "unsloth/Qwen4-35B-A3B-GGUF", "path": "Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf"},
				},
			},
		},
	})

	// Download-only (load=false) must NOT overwrite last_model_deploy.
	if _, err := h.ctrl.Command(ctx, "model.download", map[string]any{
		"id":   customID,
		"load": false,
	}); err != nil {
		t.Fatalf("download-only failed: %v", err)
	}
	if snap := h.ctrl.Snapshot(); snap["last_model_deploy"] != nil {
		t.Fatalf("download-only must not set last_model_deploy, got %#v", snap["last_model_deploy"])
	}

	// Download & load with full custom configuration.
	if _, err := h.ctrl.Command(ctx, "model.download", map[string]any{
		"id":               customID,
		"load":             true,
		"context_length":   65536,
		"temperature":      0.6,
		"engine":           "seppia",
		"speculative_mode": "dflash2",
		"kv_cache_mode":    "seal4",
		"parallel_slots":   4,
	}); err != nil {
		t.Fatalf("model.download with load=true failed: %v", err)
	}

	snap := h.ctrl.Snapshot()
	last := asMap(snap["last_model_deploy"])
	if last == nil {
		t.Fatalf("expected last_model_deploy to be recorded")
	}
	if asString(last["model_id"]) != customID ||
		asString(last["gpu"]) != "G4" ||
		asString(last["gpu_name"]) != "NVIDIA RTX PRO 6000" {
		t.Fatalf("unexpected last_model_deploy identity/gpu: %#v", last)
	}
	if ctxLen, _ := asExactInt(last["context_length"]); ctxLen != 65536 {
		t.Fatalf("expected context_length=65536, got %#v", last["context_length"])
	}
	if temp, _ := asFloat(last["temperature"]); temp != 0.6 {
		t.Fatalf("expected temperature=0.6, got %#v", last["temperature"])
	}
	if asString(last["engine"]) != "seppia" ||
		asString(last["speculative_mode"]) != "dflash2" ||
		asString(last["kv_cache_mode"]) != "seal4" {
		t.Fatalf("unexpected engine/spec/kv: %#v", last)
	}
	if ps, _ := asExactInt(last["parallel_slots"]); ps != 4 {
		t.Fatalf("expected parallel_slots=4, got %#v", last["parallel_slots"])
	}
	if asString(last["repo"]) != "unsloth/Qwen4-35B-A3B-GGUF" ||
		!strings.Contains(asString(last["filename"]), "Q8_0") {
		t.Fatalf("expected repo and filename recorded, got %#v", last)
	}

	// Verify model.saved_options is attached onto Snapshot().models.
	var foundSaved map[string]any
	for _, m := range asMapSlice(snap["models"]) {
		if asString(m["id"]) == customID {
			foundSaved = asMap(m["saved_options"])
			break
		}
	}
	if foundSaved == nil || asString(foundSaved["engine"]) != "seppia" || asString(foundSaved["kv_cache_mode"]) != "seal4" {
		t.Fatalf("expected saved_options attached on decorated model, got %#v", foundSaved)
	}

	// Unloading or deleting remote files MUST preserve last_model_deploy & saved_options.
	if _, err := h.ctrl.Command(ctx, "model.unload", map[string]any{}); err != nil {
		t.Fatalf("model.unload failed: %v", err)
	}
	if _, err := h.ctrl.Command(ctx, "model.delete", map[string]any{"id": customID}); err != nil {
		t.Fatalf("model.delete failed: %v", err)
	}

	// Failed model.load must NOT overwrite the valid last_model_deploy.
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		return nil, errors.New("remote busy")
	}
	if _, err := h.ctrl.Command(ctx, "model.load", map[string]any{
		"id":             customID,
		"context_length": 8192,
		"engine":         "llama_cpp",
	}); err == nil {
		t.Fatalf("expected failed model.load error")
	}

	// Reload a brand-new controller from the same configDir (simulating app restart + fresh VM).
	restarted := NewColabOneController(ColabOneControllerConfig{
		Root:           h.configDir,
		ConfigDir:      h.configDir,
		Background:     false,
		Vault:          NewColabOneMemoryVault(),
		Auth:           newMockAuth(),
		Models:         &mockModels{},
		ServiceBundler: defaultMockBundler(),
	})
	defer restarted.Close()

	restartedSnap := restarted.Snapshot()
	restartedLast := asMap(restartedSnap["last_model_deploy"])
	if restartedLast == nil {
		t.Fatalf("expected last_model_deploy to survive restart")
	}
	if asString(restartedLast["model_id"]) != customID ||
		asString(restartedLast["engine"]) != "seppia" ||
		asString(restartedLast["kv_cache_mode"]) != "seal4" {
		t.Fatalf("restarted last_model_deploy mismatch: %#v", restartedLast)
	}
	if ctxLen, _ := asExactInt(restartedLast["context_length"]); ctxLen != 65536 {
		t.Fatalf("restarted context_length mismatch: %#v", restartedLast["context_length"])
	}
	if ps, _ := asExactInt(restartedLast["parallel_slots"]); ps != 4 {
		t.Fatalf("restarted parallel_slots mismatch: %#v", restartedLast["parallel_slots"])
	}

	// Removing local model clears saved_options and last_model_deploy.
	if _, err := restarted.Command(ctx, "model.remove_local", map[string]any{"id": customID}); err != nil {
		t.Fatalf("model.remove_local failed: %v", err)
	}
	afterRemoveSnap := restarted.Snapshot()
	if afterRemoveSnap["last_model_deploy"] != nil {
		t.Fatalf("expected last_model_deploy cleared after RemoveLocalModel, got %#v", afterRemoveSnap["last_model_deploy"])
	}
}

func TestModelOptionsSaveValidationAndLastDeploySync(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		return map[string]any{"id": "0123456789abcdef0123456789abcdef", "state": "running"}, nil
	}
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-1",
			"protocol":     7,
			"capabilities": []any{"public_api", "llm_multi_engine", "llm_multi_concurrency"},
		},
		"models": []map[string]any{
			{"id": "qwen25-05b", "name": "Qwen 2.5 0.5B", "downloaded": true},
			{"id": "gemma4-31b", "name": "Gemma 4 31B", "downloaded": true},
		},
	})

	// Deploy gemma4-31b first.
	if _, err := h.ctrl.Command(ctx, "model.load", map[string]any{
		"id":               "gemma4-31b",
		"context_length":   32768,
		"temperature":      0.8,
		"engine":           "llama_cpp",
		"speculative_mode": "off",
		"kv_cache_mode":    "q8_0",
		"parallel_slots":   2,
	}); err != nil {
		t.Fatalf("model.load failed: %v", err)
	}

	// Saving options for a DIFFERENT model updates its saved_options without hijacking last_model_deploy.
	if _, err := h.ctrl.Command(ctx, "model.options.save", map[string]any{
		"id":             "qwen25-05b",
		"context_length": 16384,
		"temperature":    0.3,
		"engine":         "seppia",
		"kv_cache_mode":  "bf16",
		"parallel_slots": 6,
	}); err != nil {
		t.Fatalf("model.options.save for other model failed: %v", err)
	}
	snap := h.ctrl.Snapshot()
	last := asMap(snap["last_model_deploy"])
	if asString(last["model_id"]) != "gemma4-31b" {
		t.Fatalf("expected last_model_deploy to stay gemma4-31b, got %#v", last)
	}

	// Saving updated options for the SAME model updates last_model_deploy in sync.
	if _, err := h.ctrl.Command(ctx, "model.options.save", map[string]any{
		"id":             "gemma4-31b",
		"context_length": 131072,
		"temperature":    0.4,
		"engine":         "strata",
		"kv_cache_mode":  "q4_0",
		"parallel_slots": 1,
	}); err != nil {
		t.Fatalf("model.options.save for last deployed model failed: %v", err)
	}
	snap = h.ctrl.Snapshot()
	last = asMap(snap["last_model_deploy"])
	if ctxLen, _ := asExactInt(last["context_length"]); ctxLen != 131072 {
		t.Fatalf("expected last_model_deploy context_length synced to 131072, got %#v", last)
	}
	if asString(last["engine"]) != "strata" || asString(last["kv_cache_mode"]) != "q4_0" {
		t.Fatalf("expected last_model_deploy engine/kv synced, got %#v", last)
	}

	// Invalid option values are strictly rejected.
	invalidPayloads := []map[string]any{
		{"id": "gemma4-31b", "context_length": 100},
		{"id": "gemma4-31b", "temperature": 3.5},
		{"id": "gemma4-31b", "engine": "bogus"},
		{"id": "gemma4-31b", "speculative_mode": "bogus"},
		{"id": "gemma4-31b", "kv_cache_mode": "bogus"},
		{"id": "gemma4-31b", "parallel_slots": 99},
		{"id": "nonexistent-model-id", "context_length": 8192},
	}
	for _, p := range invalidPayloads {
		if _, err := h.ctrl.Command(ctx, "model.options.save", p); err == nil {
			t.Fatalf("expected model.options.save to reject %#v", p)
		}
	}
}

func TestHubInstallWithLoadAndRefreshRemoteSeedAndMigration(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	_ = h.vault.Set("runtime_session_ids", []any{"ep-l4"})
	_ = h.vault.Set("runtime_session:ep-l4", map[string]any{
		"endpoint":    "ep-l4",
		"accelerator": "L4",
	})
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if method == "GET" && path == "snapshot" {
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-l4",
					"protocol":     7,
					"loaded_model": "qwen25-05b",
					"active_options": map[string]any{
						"context_length":   32768,
						"temperature":      0.5,
						"engine":           "seppia",
						"speculative_mode": "mtp",
						"kv_cache_mode":    "seal4",
						"parallel_slots":   3,
					},
					"capabilities": []any{"public_api", "llm_multi_engine", "llm_multi_concurrency"},
					"gpu": map[string]any{
						"name":      "NVIDIA L4",
						"total_mib": 23034,
					},
				},
				"models": []map[string]any{
					{"id": "qwen25-05b", "name": "Qwen 2.5 0.5B", "downloaded": true, "loaded": true},
				},
			}, nil
		}
		return map[string]any{"id": "0123456789abcdef0123456789abcdef", "state": "running"}, nil
	}

	// 1. Passive backfill on RefreshRemote when no local last_model_deploy exists yet.
	if err := h.ctrl.RefreshRemote(ctx, ""); err != nil {
		t.Fatalf("RefreshRemote failed: %v", err)
	}
	seededLast := asMap(h.ctrl.Snapshot()["last_model_deploy"])
	if seededLast == nil || asString(seededLast["model_id"]) != "qwen25-05b" || asString(seededLast["engine"]) != "seppia" {
		t.Fatalf("expected passive backfill from active runtime, got %#v", seededLast)
	}
	if ctxLen, _ := asExactInt(seededLast["context_length"]); ctxLen != 32768 {
		t.Fatalf("expected backfilled context_length=32768, got %#v", seededLast)
	}

	// 2. hub.install with download=true & load=true updates last_model_deploy asynchronously.
	if _, err := h.ctrl.Command(ctx, "hub.install", map[string]any{
		"repo":             "bartowski/Llama-3.3-70B-GGUF",
		"filename":         "Llama-3.3-70B-Q4_K_M.gguf",
		"download":         true,
		"load":             true,
		"context_length":   16384,
		"temperature":      0.9,
		"engine":           "llama_cpp",
		"speculative_mode": "off",
		"kv_cache_mode":    "q8_0",
		"parallel_slots":   2,
	}); err != nil {
		t.Fatalf("hub.install load=true failed: %v", err)
	}
	waitUntil(t, 2*time.Second, func() bool {
		return !h.ctrl.opBusy.Load()
	})
	hubLast := asMap(h.ctrl.Snapshot()["last_model_deploy"])
	if hubLast == nil || asString(hubLast["repo"]) != "bartowski/Llama-3.3-70B-GGUF" || asString(hubLast["engine"]) != "llama_cpp" {
		t.Fatalf("expected hub.install load=true to record last_model_deploy, got %#v", hubLast)
	}

	// 3. Migration export + import round-trip preserves last_model_deploy and model_deploy_options.
	migPayload, err := h.ctrl.ExportMigrationPayload([]string{migration.ModuleLibraryWorkflows}, "0.1.61", "linux", nil)
	if err != nil {
		t.Fatalf("ExportMigrationPayload failed: %v", err)
	}
	dstDir := t.TempDir()
	dst := NewColabOneController(ColabOneControllerConfig{
		ConfigDir:      dstDir,
		Vault:          NewColabOneMemoryVault(),
		ServiceBundler: defaultMockBundler(),
		Models:         &mockModels{},
	})
	defer dst.Close()

	if _, err := dst.ApplyMigrationPayload(ctx, migPayload, []string{migration.ModuleLibraryWorkflows}); err != nil {
		t.Fatalf("ApplyMigrationPayload failed: %v", err)
	}
	migratedLast := asMap(dst.Snapshot()["last_model_deploy"])
	if migratedLast == nil || asString(migratedLast["repo"]) != "bartowski/Llama-3.3-70B-GGUF" {
		t.Fatalf("expected migrated last_model_deploy preserved, got %#v", migratedLast)
	}
	if ctxLen, _ := asExactInt(migratedLast["context_length"]); ctxLen != 16384 {
		t.Fatalf("expected migrated context_length=16384, got %#v", migratedLast)
	}
}

func TestHubReposMetaFetchCachePersistenceAndMigration(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	fetchCalls := 0
	h.hub.reposMetaFn = func(ctx context.Context, repos []string, token string) (map[string]map[string]any, error) {
		fetchCalls++
		out := make(map[string]map[string]any, len(repos))
		for _, r := range repos {
			if strings.EqualFold(r, "nokeepai/Qwen4-35B-A3B-Unbound-GGUF") {
				out[strings.ToLower(r)] = map[string]any{
					"repo":      "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
					"downloads": 54321,
					"likes":     987,
					"updated":   "2026-12-19T10:00:00Z",
					"params":    "35B-A3B",
					"license":   "apache-2.0",
					"gated":     false,
				}
			}
		}
		return out, nil
	}

	// 1. First hub.repos_meta fetches from HubClient, updates commonRepos, and persists to library.json.
	res, err := h.ctrl.Command(ctx, "hub.repos_meta", map[string]any{
		"repos": []any{"nokeepai/Qwen4-35B-A3B-Unbound-GGUF", "invalid"},
	})
	if err != nil {
		t.Fatalf("hub.repos_meta failed: %v", err)
	}
	resMap := asMap(res)
	if fetchCalls != 1 || asIntOrZero(resMap["fetched"]) != 1 {
		t.Fatalf("expected 1 fetch call and fetched=1, got calls=%d res=%#v", fetchCalls, resMap)
	}
	items := asMap(resMap["items"])
	entry := asMap(items["nokeepai/qwen4-35b-a3b-unbound-gguf"])
	if asIntOrZero(entry["downloads"]) != 54321 || asIntOrZero(entry["likes"]) != 987 || asString(entry["license"]) != "apache-2.0" {
		t.Fatalf("unexpected hub.repos_meta entry: %#v", entry)
	}

	// Verify Snapshot() exposes hub_repo_meta AND updated common_repos downloads/likes.
	snap := h.ctrl.Snapshot()
	snapMeta := asMap(asMap(snap["hub_repo_meta"])["nokeepai/qwen4-35b-a3b-unbound-gguf"])
	if asIntOrZero(snapMeta["downloads"]) != 54321 || asIntOrZero(snapMeta["likes"]) != 987 {
		t.Fatalf("expected Snapshot().hub_repo_meta populated, got %#v", snapMeta)
	}
	var syncedCommonRepo map[string]any
	for _, bm := range asMapSlice(snap["common_repos"]) {
		if strings.EqualFold(asString(bm["repo"]), "nokeepai/Qwen4-35B-A3B-Unbound-GGUF") {
			syncedCommonRepo = bm
			break
		}
	}
	if syncedCommonRepo == nil || asIntOrZero(syncedCommonRepo["downloads"]) != 54321 || asIntOrZero(syncedCommonRepo["likes"]) != 987 {
		t.Fatalf("expected matching common_repos stats synced, got %#v", syncedCommonRepo)
	}

	// 2. Second call within TTL hits cache without calling HubClient again.
	res2, err := h.ctrl.Command(ctx, "hub.repos_meta", map[string]any{
		"repos": []any{"nokeepai/Qwen4-35B-A3B-Unbound-GGUF"},
	})
	if err != nil {
		t.Fatalf("cached hub.repos_meta failed: %v", err)
	}
	if fetchCalls != 1 || asIntOrZero(asMap(res2)["fetched"]) != 0 {
		t.Fatalf("expected TTL cache hit, got calls=%d res=%#v", fetchCalls, res2)
	}

	// 3. Force=true bypasses TTL cache.
	if _, err := h.ctrl.Command(ctx, "hub.repos_meta", map[string]any{
		"repos": []any{"nokeepai/Qwen4-35B-A3B-Unbound-GGUF"},
		"force": true,
	}); err != nil {
		t.Fatalf("forced hub.repos_meta failed: %v", err)
	}
	if fetchCalls != 2 {
		t.Fatalf("expected force=true to trigger second fetch, got calls=%d", fetchCalls)
	}

	// 4. common_repo.save caches passed community metadata immediately.
	if _, err := h.ctrl.Command(ctx, "common_repo.save", map[string]any{
		"repo":      "unsloth/DeepSeek-V4.1-Flash-1214-GGUF",
		"name":      "DeepSeek-V4.1-Flash-1214-GGUF",
		"downloads": 88888,
		"likes":     1234,
		"updated":   "2026-12-20T00:00:00Z",
		"params":    "125B-A6B",
		"license":   "mit",
		"gated":     true,
	}); err != nil {
		t.Fatalf("common_repo.save failed: %v", err)
	}
	savedMeta := asMap(asMap(h.ctrl.Snapshot()["hub_repo_meta"])["unsloth/deepseek-v4.1-flash-1214-gguf"])
	if asIntOrZero(savedMeta["downloads"]) != 88888 || asIntOrZero(savedMeta["likes"]) != 1234 || !asBool(savedMeta["gated"]) || asString(savedMeta["license"]) != "mit" {
		t.Fatalf("expected common_repo.save to populate hub_repo_meta, got %#v", savedMeta)
	}

	// 5. Persists across restart AND migration round-trip.
	restarted := NewColabOneController(ColabOneControllerConfig{
		Root:           h.configDir,
		ConfigDir:      h.configDir,
		Background:     false,
		Vault:          NewColabOneMemoryVault(),
		Auth:           newMockAuth(),
		Models:         &mockModels{},
		ServiceBundler: defaultMockBundler(),
	})
	defer restarted.Close()
	restartedMeta := asMap(asMap(restarted.Snapshot()["hub_repo_meta"])["nokeepai/qwen4-35b-a3b-unbound-gguf"])
	if asIntOrZero(restartedMeta["downloads"]) != 54321 || asIntOrZero(restartedMeta["likes"]) != 987 {
		t.Fatalf("expected hub_repo_meta persisted across restart, got %#v", restartedMeta)
	}

	migPayload, err := restarted.ExportMigrationPayload([]string{migration.ModuleLibraryWorkflows}, "0.1.61", "linux", nil)
	if err != nil {
		t.Fatalf("ExportMigrationPayload failed: %v", err)
	}
	dst := NewColabOneController(ColabOneControllerConfig{
		ConfigDir:      t.TempDir(),
		Vault:          NewColabOneMemoryVault(),
		ServiceBundler: defaultMockBundler(),
		Models:         &mockModels{},
	})
	defer dst.Close()
	if _, err := dst.ApplyMigrationPayload(ctx, migPayload, []string{migration.ModuleLibraryWorkflows}); err != nil {
		t.Fatalf("ApplyMigrationPayload failed: %v", err)
	}
	migratedMeta := asMap(asMap(dst.Snapshot()["hub_repo_meta"])["unsloth/deepseek-v4.1-flash-1214-gguf"])
	if asIntOrZero(migratedMeta["downloads"]) != 88888 || asString(migratedMeta["license"]) != "mit" {
		t.Fatalf("expected hub_repo_meta preserved across migration, got %#v", migratedMeta)
	}
}

func TestAuditRegressionsRemoteOnlyDeployCooldownRedirectAndPartialSave(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	// 1. Deploying a remote-only non-preset model preserves it in customModels across restart.
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		return map[string]any{"id": "0123456789abcdef0123456789abcdef", "state": "running"}, nil
	}
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-remote-only",
			"protocol":     7,
			"capabilities": []any{"public_api", "llm_multi_engine"},
		},
		"models": []map[string]any{
			{
				"id":         "hf-remote-only-1",
				"name":       "Remote-Only-Model",
				"downloaded": true,
				"files": []map[string]any{
					{"repo": "org/Remote-Only-Model", "path": "model-Q4_K_M.gguf", "size": 4096},
				},
			},
		},
	})
	if _, err := h.ctrl.Command(ctx, "model.load", map[string]any{
		"id":             "hf-remote-only-1",
		"context_length": 32768,
		"temperature":    0.5,
		"engine":         "llama_cpp",
	}); err != nil {
		t.Fatalf("model.load remote-only failed: %v", err)
	}
	restarted := NewColabOneController(ColabOneControllerConfig{
		Root:           h.configDir,
		ConfigDir:      h.configDir,
		Background:     false,
		Vault:          NewColabOneMemoryVault(),
		Auth:           newMockAuth(),
		Models:         &mockModels{},
		ServiceBundler: defaultMockBundler(),
	})
	defer restarted.Close()
	snap := restarted.Snapshot()
	foundAfterRestart := false
	for _, m := range asMapSlice(snap["models"]) {
		if asString(m["id"]) == "hf-remote-only-1" {
			foundAfterRestart = true
			break
		}
	}
	if !foundAfterRestart {
		t.Fatalf("expected remote-only deployed model preserved in customModels after restart")
	}

	// 2. 404 cooldown prevents repeated Hub fetches; force=true bypasses cooldown; dot segments rejected.
	// Also verify redirected/renamed HF repos mirror under both requested and canonical keys.
	calls := 0
	h.hub.reposMetaFn = func(ctx context.Context, repos []string, token string) (map[string]map[string]any, error) {
		calls++
		out := make(map[string]map[string]any)
		for _, r := range repos {
			if strings.EqualFold(r, "old-org/Moved-Model") {
				out[strings.ToLower(r)] = map[string]any{
					"repo":      "new-org/Moved-Model",
					"downloads": 7777,
					"likes":     88,
					"updated":   "2026-12-20T00:00:00Z",
				}
			}
		}
		return out, nil
	}
	res1, err := h.ctrl.Command(ctx, "hub.repos_meta", map[string]any{
		"repos": []any{"missing-org/Deleted-Repo", "old-org/Moved-Model", "../evil", "org/.."},
	})
	if err != nil {
		t.Fatalf("hub.repos_meta first call failed: %v", err)
	}
	if calls != 1 {
		t.Fatalf("expected 1 hub call, got %d", calls)
	}
	items1 := asMap(asMap(res1)["items"])
	if asIntOrZero(asMap(items1["old-org/moved-model"])["downloads"]) != 7777 ||
		asIntOrZero(asMap(items1["new-org/moved-model"])["downloads"]) != 7777 {
		t.Fatalf("expected renamed repo mirrored under both requested and canonical keys, got %#v", items1)
	}
	// Second call hits both positive cache (renamed repo) and negative cooldown (404 repo): 0 hub calls!
	if _, err := h.ctrl.Command(ctx, "hub.repos_meta", map[string]any{
		"repos": []any{"missing-org/Deleted-Repo", "old-org/Moved-Model"},
	}); err != nil {
		t.Fatalf("hub.repos_meta second call failed: %v", err)
	}
	if calls != 1 {
		t.Fatalf("expected cooldown & cache to prevent second hub call, got %d", calls)
	}
	// Force=true bypasses cooldown.
	if _, err := h.ctrl.Command(ctx, "hub.repos_meta", map[string]any{
		"repos": []any{"missing-org/Deleted-Repo"},
		"force": true,
	}); err != nil {
		t.Fatalf("hub.repos_meta force call failed: %v", err)
	}
	if calls != 2 {
		t.Fatalf("expected force=true to bypass cooldown, got calls=%d", calls)
	}

	// 3. Partial common_repo.save without downloads/likes preserves existing cached counts.
	if _, err := h.ctrl.Command(ctx, "common_repo.save", map[string]any{
		"repo":   "new-org/Moved-Model",
		"name":   "Moved Model",
		"params": "35B-A3B",
	}); err != nil {
		t.Fatalf("partial common_repo.save failed: %v", err)
	}
	preserved := asMap(asMap(h.ctrl.Snapshot()["hub_repo_meta"])["new-org/moved-model"])
	if asIntOrZero(preserved["downloads"]) != 7777 || asIntOrZero(preserved["likes"]) != 88 || asString(preserved["params"]) != "35B-A3B" {
		t.Fatalf("expected partial common_repo.save to preserve downloads/likes and merge params, got %#v", preserved)
	}
}

func TestHubReposMetaCancelledContextDoesNotPoisonNegativeCache(t *testing.T) {
	h := newTestHarness(t, false)
	calls := 0
	h.hub.reposMetaFn = func(ctx context.Context, repos []string, token string) (map[string]map[string]any, error) {
		calls++
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return map[string]map[string]any{
			"cancel-org/model-a": {
				"repo":      "cancel-org/model-a",
				"downloads": 1234,
				"likes":     56,
			},
		}, nil
	}

	cancelCtx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := h.ctrl.Command(cancelCtx, "hub.repos_meta", map[string]any{
		"repos": []any{"cancel-org/model-a"},
	}); err != nil {
		t.Fatalf("hub.repos_meta with cancelled ctx failed: %v", err)
	}
	if calls != 1 {
		t.Fatalf("expected 1 hub call, got %d", calls)
	}

	// Subsequent call with live context must NOT be suppressed by negative cooldown.
	res, err := h.ctrl.Command(context.Background(), "hub.repos_meta", map[string]any{
		"repos": []any{"cancel-org/model-a"},
	})
	if err != nil {
		t.Fatalf("second hub.repos_meta failed: %v", err)
	}
	if calls != 2 || asIntOrZero(asMap(res)["fetched"]) != 1 {
		t.Fatalf("expected cancelled request not to poison negative cache, calls=%d res=%#v", calls, res)
	}
}
