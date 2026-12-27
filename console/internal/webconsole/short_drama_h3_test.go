package webconsole

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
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
