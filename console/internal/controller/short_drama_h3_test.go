package controller

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const (
	dramaTestKey  = "test-only-placeholder"
	dramaTestPaid = `{"quality":"final","delivery":"h3_1080","h3_confirmed":true,"title":"片场"}`
	dramaTestSR   = `{"quality":"final","delivery":"sr1080"}`
)

func dramaTestRequest(episode string) map[string]any {
	return map[string]any{
		"workflow_id": "short-drama-h3",
		"overrides":   map[string]any{"pipeline.episode_json": episode},
		"inputs":      map[string]any{"pipeline.image_1": strings.Repeat("1", 32)},
		"_run_meta":   map[string]any{"workflow_name": "短剧片场"},
	}
}

func dramaTestReady(h *testHarness, ep string, capable bool) {
	h.provider.addManagedSession(ep, "A100", "STANDARD", true)
	caps := []string{"comfyui", "comfyui_short_drama_h3", "comfyui_share_guard"}
	if capable {
		caps = append(caps, "comfyui_short_drama_1080p")
	}
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"id": ep, "state": "ready", "capabilities": caps}})
}

func dramaTestConfigure(t *testing.T, c *ColabOneController, key string) {
	t.Helper()
	res, err := c.Command(context.Background(), "short_drama.h3_configure", map[string]any{"region": "global", "api_key": key})
	if err != nil || asMap(res)["configured"] != (key != "") || len(asMap(res)) != 2 {
		t.Fatalf("unexpected configure reply: %v %v", res, err)
	}
}

func dramaTestAuthorize(t *testing.T, c *ColabOneController) map[string]any {
	t.Helper()
	req := dramaTestRequest(dramaTestPaid)
	res, err := c.Command(context.Background(), "short_drama.h3_authorize", map[string]any{"episode_json": dramaTestPaid, "inputs": req["inputs"]})
	if err != nil || asString(asMap(res)["authorization"]) == "" || len(asMap(res)) != 1 {
		t.Fatalf("authorization failed: %v", err)
	}
	req["_h3_authorization"] = asMap(res)["authorization"]
	return req
}

func TestShortDramaH3VaultAndAccess(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()
	status := func(configured bool, region string) {
		t.Helper()
		reply, err := h.ctrl.Command(ctx, "short_drama.h3_status", nil)
		m := asMap(reply)
		if err != nil || len(m) != 2 || m["region"] != region || m["configured"] != configured {
			t.Fatalf("status: %v %v", m, err)
		}
	}
	status(false, "cn")
	dramaTestConfigure(t, h.ctrl, dramaTestKey)
	status(true, "global")
	for _, payload := range []map[string]any{
		{"region": "cn"}, {"region": "cn", "api_key": nil}, {"region": "cn", "api_key": "  "},
		{"region": "other", "api_key": "ok"}, {"region": "cn", "api_key": "x\ny"},
		{"region": "cn", "api_key": strings.Repeat("x", 513)},
	} {
		if _, err := h.ctrl.Command(ctx, "short_drama.h3_configure", payload); err == nil {
			t.Fatal("invalid credentials accepted")
		}
	}
	for _, action := range []string{"short_drama.h3_status", "short_drama.h3_configure", "short_drama.h3_authorize"} {
		if _, err := h.ctrl.Command(ctx, action, map[string]any{"_share_id": "guest", "api_key": "", "region": "cn"}); err == nil {
			t.Fatalf("guest access to %s", action)
		}
	}
	status(true, "global")
	dramaTestReady(h, "ep-drama", true)
	if _, err := h.ctrl.Command(ctx, "short_drama.h3_authorize", map[string]any{"episode_json": dramaTestSR}); err == nil {
		t.Fatal("granted authorization for local upscale")
	}
	req := dramaTestAuthorize(t, h.ctrl)
	dramaTestConfigure(t, h.ctrl, "")
	status(false, "cn")
	if _, exists := h.vault.Get(colabOneDramaH3Vault); exists {
		t.Fatal("key still stored")
	}
	dramaTestConfigure(t, h.ctrl, dramaTestKey)
	if _, err := h.ctrl.Command(ctx, "comfyui.run", req); err == nil {
		t.Fatal("old authorization survived deleting credentials")
	}
}

func TestShortDramaH3BoundSubmission(t *testing.T) {
	h := newTestHarness(t, false)
	h.ctrl.comfy = realComfyTestAdapter{}
	ctx := context.Background()
	dramaTestReady(h, "ep-drama", true)
	dramaTestConfigure(t, h.ctrl, dramaTestKey)
	var sent map[string]any
	submissions := 0
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if path != "comfyui/run" {
			return nil, errors.New("offline")
		}
		submissions++
		if opts.Endpoint != "ep-drama" {
			t.Fatalf("unbound endpoint %q", opts.Endpoint)
		}
		sent = deepCopyMap(asMap(body))
		if submissions == 2 {
			return nil, errors.New("echo " + dramaTestKey)
		}
		return map[string]any{"id": "task-paid", "state": "queued", "error": dramaTestKey, "message": dramaTestKey}, nil
	}
	req := dramaTestAuthorize(t, h.ctrl)
	token := asString(req["_h3_authorization"])
	res, err := h.ctrl.Command(ctx, "comfyui.run", req)
	if err != nil || asMap(res)["id"] != "task-paid" || asMap(res)["state"] != "queued" || len(asMap(res)) != 2 {
		t.Fatalf("bad submission ack: %v %v", res, err)
	}
	if sent["minimax_api_key"] != dramaTestKey || sent["minimax_region"] != "global" || asMap(sent["overrides"])["pipeline.episode_json"] != dramaTestPaid {
		t.Fatal("wire request missing credentials or exact confirmation")
	}
	encoded, _ := json.Marshal(sent)
	if strings.Contains(string(encoded), token) || strings.Contains(string(encoded), "_h3_authorization") || strings.Count(string(encoded), dramaTestKey) != 1 || req["minimax_api_key"] != nil {
		t.Fatal("transient fields escaped their boundary")
	}
	file, err := os.ReadFile(filepath.Join(h.configDir, colabOneOutputProvenanceFilename))
	if err != nil || !strings.Contains(string(file), "h3_1080") {
		t.Fatalf("missing paid task provenance: %v", err)
	}
	snap, _ := json.Marshal(h.ctrl.Snapshot())
	for _, v := range []string{token, dramaTestKey, "minimax_api_key", "h3_confirmed", "minimax_region"} {
		if strings.Contains(string(file), v) || strings.Contains(string(snap), v) {
			t.Fatal("sensitive data in snapshot or provenance")
		}
	}
	if _, err := h.ctrl.Command(ctx, "comfyui.run", req); err == nil || submissions != 1 {
		t.Fatal("same authorization was replayed")
	}
	req = dramaTestAuthorize(t, h.ctrl)
	if _, err := h.ctrl.Command(ctx, "comfyui.run", req); err == nil || strings.Contains(err.Error(), dramaTestKey) {
		t.Fatal("untrusted remote error reached the client")
	}
	if _, err := h.ctrl.Command(ctx, "comfyui.run", req); err == nil || submissions != 2 {
		t.Fatal("network failure replayed a paid submit")
	}
}

func TestShortDramaH3IsolationAndExpiry(t *testing.T) {
	for _, name := range []string{"no_confirm", "no_token", "edit", "asset", "extra", "guest", "share_ep", "skip_release", "other_workflow", "one_shot", "expiry", "changed_ep", "guest_owned", "capability_lost"} {
		t.Run(name, func(t *testing.T) {
			h := newTestHarness(t, false)
			h.ctrl.comfy = realComfyTestAdapter{}
			dramaTestReady(h, "ep-drama", true)
			dramaTestConfigure(t, h.ctrl, dramaTestKey)
			req := dramaTestAuthorize(t, h.ctrl)
			action := "comfyui.run"
			switch name {
			case "no_confirm":
				req = dramaTestRequest(`{"quality":"final","delivery":"h3_1080"}`)
			case "no_token":
				delete(req, "_h3_authorization")
			case "edit":
				asMap(req["overrides"])["pipeline.episode_json"] = strings.ReplaceAll(dramaTestPaid, "片场", "新片场")
			case "asset":
				asMap(req["inputs"])["pipeline.image_1"] = strings.Repeat("2", 32)
			case "extra":
				asMap(req["overrides"])["pipeline.custom"] = "changed"
			case "guest":
				asMap(req["_run_meta"])["_share_id"] = "guest"
			case "share_ep":
				req["_share_endpoint"] = "ep-drama"
			case "skip_release":
				req["skip_auto_release"] = true
			case "other_workflow":
				req["workflow_id"] = "other"
			case "one_shot":
				action = "comfyui.one_shot.start"
				delete(req, "_h3_authorization")
			case "expiry":
				h.ctrl.h3Grant.expires = time.Now().Add(-time.Second)
			case "changed_ep":
				dramaTestReady(h, "other", true)
			case "guest_owned":
				h.ctrl.mu.Lock()
				h.ctrl.shareReleaseOverrides = map[string]colabOneShareReleaseOverride{"ep-drama": {ShareID: "guest"}}
				h.ctrl.mu.Unlock()
			case "capability_lost":
				dramaTestReady(h, "ep-drama", false)
			}
			if _, err := h.ctrl.Command(context.Background(), action, req); err == nil || len(h.provider.rpcCalls) > 0 {
				t.Fatalf("%s reached a remote operation or was accepted", name)
			}
		})
	}
}

func TestShortDramaHDWithoutCredentials(t *testing.T) {
	h := newTestHarness(t, false)
	h.ctrl.comfy = realComfyTestAdapter{}
	ctx := context.Background()
	dramaTestReady(h, "ep-drama", false)
	for _, raw := range []string{dramaTestSR, dramaTestPaid} {
		if _, err := h.ctrl.Command(ctx, "comfyui.run", dramaTestRequest(raw)); err == nil || !strings.Contains(err.Error(), "热更新") {
			t.Fatal("missing remote capability was not rejected")
		}
	}
	dramaTestReady(h, "ep-drama", true)
	for _, raw := range []string{
		`{"quality":"draft","delivery":"sr1080"}`,
		`{"quality":"final","h3_confirmed":true}`,
		`{"quality":"final","delivery":"h3_1080","h3_confirmed":"true"}`,
		`{"quality":"final","delivery":"sr1080","minimax_api_key":"inline"}`,
	} {
		if _, err := h.ctrl.Command(ctx, "comfyui.run", dramaTestRequest(raw)); err == nil {
			t.Fatal("invalid delivery accepted")
		}
	}
	for _, key := range []string{"minimax_api_key", "minimax_region", "_h3_authorization"} {
		req := dramaTestRequest(dramaTestSR)
		req[key] = "inline"
		if _, err := h.ctrl.Command(ctx, "comfyui.run", req); err == nil {
			t.Fatalf("client injected %s", key)
		}
		delete(req, key)
		asMap(req["overrides"])["pipeline."+key] = "inline"
		if _, err := h.ctrl.Command(ctx, "comfyui.run", req); err == nil {
			t.Fatalf("client injected %s into overrides", key)
		}
	}
	if len(h.provider.rpcCalls) != 0 {
		t.Fatal("invalid request reached remote")
	}
	runs := 0
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if path != "comfyui/run" {
			return nil, errors.New("offline")
		}
		runs++
		if colabOneDramaReservedFields(asMap(body)) {
			t.Fatal("unexpected official fields on free request")
		}
		return map[string]any{"state": "running"}, nil
	}
	for i, raw := range []string{dramaTestSR, dramaTestSR, `{"quality":"draft"}`, `{"quality":"final","delivery":""}`} {
		if i == 1 {
			dramaTestConfigure(t, h.ctrl, dramaTestKey)
		}
		dramaTestReady(h, "ep-drama", i < 2)
		if _, err := h.ctrl.Command(ctx, "comfyui.run", dramaTestRequest(raw)); err != nil {
			t.Fatalf("free or legacy request failed: %v", err)
		}
	}
	if runs != 4 {
		t.Fatalf("got %d runs", runs)
	}
}

func TestColabOneDramaOfficialRejectsIndependentMotionBeforeAuthorization(t *testing.T) {
	for _, field := range []string{`"motion_sheets":["input:pipeline.motion"]`, `"motion_video":"local"`} {
		raw := strings.TrimSuffix(dramaTestPaid, "}") + `,"shots":[{` + field + `}]}`
		if _, err := colabOneDramaDelivery(raw); err == nil || !strings.Contains(err.Error(), "运动参考") {
			t.Fatalf("unexpected result %v", err)
		}
		if _, err := colabOneDramaDelivery(strings.TrimSuffix(dramaTestSR, "}") + `,"shots":[{` + field + `}]}`); err != nil {
			t.Fatal(err)
		}
	}
}

func TestColabOneDramaOfficialRejectsContinuationBeforeAuthorization(t *testing.T) {
	const shots = `,"shots":[{},{"continue_previous":true}]}`
	if _, err := colabOneDramaDelivery(strings.TrimSuffix(dramaTestPaid, "}") + shots); err == nil || !strings.Contains(err.Error(), "接续上镜") {
		t.Fatalf("expected local-only continuation, got %v", err)
	}
	if _, err := colabOneDramaDelivery(strings.TrimSuffix(dramaTestSR, "}") + shots); err != nil {
		t.Fatal(err)
	}
}

func TestColabOneDramaOfficialRejectsSubtitleRepackageOnly(t *testing.T) {
	rawPaid := strings.TrimSuffix(dramaTestPaid, "}") + `,"subtitles":{"mode":"auto","repackage_only":true}}`
	if _, err := colabOneDramaDelivery(rawPaid); err == nil || !strings.Contains(err.Error(), "仅重压字幕") {
		t.Fatalf("expected repackage_only rejection on h3_1080, got %v", err)
	}
	rawSR := strings.TrimSuffix(dramaTestSR, "}") + `,"subtitles":{"mode":"auto","repackage_only":true}}`
	if _, err := colabOneDramaDelivery(rawSR); err != nil {
		t.Fatalf("unexpected error for repackage_only on sr1080: %v", err)
	}
}
