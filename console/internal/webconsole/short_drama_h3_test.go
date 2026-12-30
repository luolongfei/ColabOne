package webconsole

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestShortDramaH3GuestAndWebStayUnprivileged(t *testing.T) {
	const shareID = "drama0123456"
	calls := 0
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(context.Context, string, map[string]any) (string, error) {
			calls++
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID: shareID, WorkflowIDs: []string{"short-drama-h3"},
		AllowGPUUse: true, AllowExternalAPI: true,
	}
	paid := map[string]any{"workflow_id": "short-drama-h3", "overrides": map[string]any{"pipeline.episode_json": `{"delivery":"h3_1080","quality":"final","h3_confirmed":true}`}}
	for _, tc := range []struct {
		action  string
		payload map[string]any
	}{
		{"short_drama.h3_status", nil},
		{"short_drama.h3_configure", map[string]any{"api_key": "inline", "region": "cn"}},
		{"short_drama.h3_authorize", nil},
		{"comfyui.run", paid},
		{"comfyui.one_shot.start", paid},
		{"comfyui.run", map[string]any{"_h3_authorization": "unexpected"}},
		{"comfyui.run", map[string]any{"minimax_api_key": "inline"}},
	} {
		body, _ := json.Marshal(map[string]any{"action": tc.action, "payload": tc.payload})
		for _, guest := range []bool{true, false} {
			rec := httptest.NewRecorder()
			req := httptest.NewRequest(http.MethodPost, "/api/command", bytes.NewReader(body))
			if guest {
				wc.handleShareCommand(rec, req, shareID)
			} else {
				wc.handleCommand(rec, req)
			}
			if rec.Code != http.StatusForbidden {
				t.Fatalf("%s guest=%v allowed: %d %s", tc.action, guest, rec.Code, rec.Body.String())
			}
		}
	}
	if calls != 0 {
		t.Fatalf("privileged operations reached host bridge %d times", calls)
	}
	if colabOnePrivateDramaRequest("comfyui.run", map[string]any{"workflow_id": "short-drama-h3", "overrides": map[string]any{"pipeline.episode_json": `{"quality":"final","delivery":"sr1080"}`}}) {
		t.Fatal("Colab upscale should be available without a key")
	}
}

func TestShortDramaH3ReferenceOwnershipGuards(t *testing.T) {
	const shareID = "drama0123456"
	const ownedID = "11111111111111111111111111111111"
	const foreignID = "22222222222222222222222222222222"

	runCalls := 0
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return `{"runtime":{"state":"ready","id":"rt-drama","tasks":[]},"workflows":[{"id":"short-drama-h3","fields":[{"key":"pipeline.episode_json","field_type":"text"}]}],"comfy_outputs":[]}`, nil
			}
			if method == "comfyui.run" {
				runCalls++
				return `{"id":"33333333333333333333333333333333","state":"running"}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID:          shareID,
		WorkflowIDs: []string{"short-drama-h3"},
		AllowGPUUse: true,
	}
	wc.recordShareInput(shareID, ownedID)

	sendRun := func(episodeJSON string) *httptest.ResponseRecorder {
		body, _ := json.Marshal(map[string]any{
			"action": "comfyui.run",
			"payload": map[string]any{
				"workflow_id": "short-drama-h3",
				"overrides": map[string]any{
					"pipeline.episode_json": episodeJSON,
				},
			},
		})
		req := httptest.NewRequest(http.MethodPost, "/api/share/command", bytes.NewReader(body))
		rec := httptest.NewRecorder()
		wc.handleShareCommand(rec, req, shareID)
		return rec
	}

	// Negative IDOR cases must all be rejected with 403 before reaching the bridge.
	blockedPayloads := []struct {
		name string
		raw  string
	}{
		{"unowned motion_sheets", `{"shots":[{"start_keyframe":"input_id:` + ownedID + `","motion_sheets":["input_id:` + foreignID + `"]}]}`},
		{"unowned custom_font", `{"shots":[{"start_keyframe":"input_id:` + ownedID + `"}],"subtitles":{"style":{"custom_font":"input_id:` + foreignID + `"}}}`},
		{"hidden nested unowned input_id", `{"shots":[{"start_keyframe":"input_id:` + ownedID + `"}],"extra":{"nested":["input_id:` + foreignID + `"]}}`},
		{"malformed episode json", `{"shots":[{"start_keyframe":"input_id:` + ownedID + `"`},
	}
	for _, tc := range blockedPayloads {
		rec := sendRun(tc.raw)
		if rec.Code != http.StatusForbidden {
			t.Fatalf("%s expected 403, got %d body=%s", tc.name, rec.Code, rec.Body.String())
		}
	}
	if runCalls != 0 {
		t.Fatalf("blocked short-drama IDOR requests must never hit comfyui.run, got %d calls", runCalls)
	}

	// Positive case with owned motion_sheets and custom_font succeeds.
	okJSON := `{"shots":[{"start_keyframe":"input_id:` + ownedID + `","motion_sheets":["input_id:` + ownedID + `"]}],"subtitles":{"style":{"custom_font":"input_id:` + ownedID + `"}}}`
	okRec := sendRun(okJSON)
	if okRec.Code != http.StatusOK || runCalls != 1 {
		t.Fatalf("owned short-drama refs expected 200 with 1 run call, got %d calls=%d body=%s", okRec.Code, runCalls, okRec.Body.String())
	}
}

func TestShortDramaCreateLargeBodyAndSemaphoreDecoupling(t *testing.T) {
	const shareID = "drama2345678"
	createCalls := 0
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "short_drama.create" {
				createCalls++
				return `{"ok":true}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID:               shareID,
		WorkflowIDs:      []string{"short-drama-h3"},
		AllowExternalAPI: true,
	}

	// 1. >2 MiB (3 MiB) guest short_drama.create image payload must succeed (not 413).
	largeImg := "data:image/png;base64," + strings.Repeat("A", 3<<20)
	largeBody, _ := json.Marshal(map[string]any{
		"action": "short_drama.create",
		"payload": map[string]any{
			"mode":   "scene",
			"images": []string{largeImg},
		},
	})
	largeReq := httptest.NewRequest(http.MethodPost, "/api/share/command", bytes.NewReader(largeBody))
	largeRec := httptest.NewRecorder()
	wc.handleShareCommand(largeRec, largeReq, shareID)
	if largeRec.Code != http.StatusOK || createCalls != 1 {
		t.Fatalf("3 MiB short_drama.create expected 200, got %d calls=%d body=%s", largeRec.Code, createCalls, largeRec.Body.String())
	}

	// 2. >32 MiB short_drama.create payload must still be rejected with 413.
	tooBigReq := httptest.NewRequest(http.MethodPost, "/api/share/command", strings.NewReader(`{"action":"short_drama.create","payload":{"mode":"scene"}}`))
	tooBigReq.ContentLength = maxWorkflowShareDramaCreateBodyBytes + 1
	tooBigRec := httptest.NewRecorder()
	wc.handleShareCommand(tooBigRec, tooBigReq, shareID)
	if tooBigRec.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf(">32 MiB short_drama.create expected 413, got %d body=%s", tooBigRec.Code, tooBigRec.Body.String())
	}

	// 3. Lightweight text-only short_drama.create (<= 2 MiB) must NOT contend on shareUploadSem.
	for i := 0; i < cap(wc.shareUploadSem); i++ {
		wc.shareUploadSem <- struct{}{}
	}
	defer func() {
		for i := 0; i < cap(wc.shareUploadSem); i++ {
			<-wc.shareUploadSem
		}
	}()
	textBody, _ := json.Marshal(map[string]any{
		"action": "short_drama.create",
		"payload": map[string]any{
			"mode":  "director",
			"input": "scene dialogue prompt",
		},
	})
	textReq := httptest.NewRequest(http.MethodPost, "/api/share/command", bytes.NewReader(textBody))
	textRec := httptest.NewRecorder()
	wc.handleShareCommand(textRec, textReq, shareID)
	if textRec.Code != http.StatusOK || createCalls != 2 {
		t.Fatalf("text-only short_drama.create must bypass saturated shareUploadSem, got %d calls=%d body=%s", textRec.Code, createCalls, textRec.Body.String())
	}
}
