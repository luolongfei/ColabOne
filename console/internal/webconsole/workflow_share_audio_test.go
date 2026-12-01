package webconsole

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func colabOneAudioShareCommand(w *ColabOneWebConsole, shareID, action string, payload map[string]any) *httptest.ResponseRecorder {
	body, _ := json.Marshal(map[string]any{"action": action, "payload": payload})
	req := httptest.NewRequest(http.MethodPost, "/api/share/command", strings.NewReader(string(body)))
	rec := httptest.NewRecorder()
	w.handleShareCommand(rec, req, shareID)
	return rec
}

func TestWorkflowShareAudioExtractAndAudioLibraryIsolation(t *testing.T) {
	const shareID = "23456789abcd"
	var seenScopedShareID string
	var seenTaskID string

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			switch action {
			case "snapshot":
				return `{"runtime":{"state":"ready","id":"rt_audio_01","capabilities":["comfyui_audio_extract","comfyui_audio_extract_task_id"],"tasks":[]},"comfyui":{"workflows":[{"id":"audio-extract-studio","name":"万能声音与角色干声提取"}]}}`, nil
			case "audio.library.list":
				seenScopedShareID = shareAsString(payload["_share_id"])
				return `{"ok":true,"items":[],"counts":{"all":0},"total":0,"max_count":40,"can_drive_sync":false}`, nil
			case "audio.extract.upload.init":
				return `{"ok":true,"upload_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","chunk_size":4194304}`, nil
			case "audio.extract.probe":
				seenTaskID = shareAsString(payload["_share_task_id"])
				return `{"ok":true,"media_input_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","faces":[],"keyframes":[]}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID:          shareID,
		WorkflowIDs: []string{"audio-extract-studio"},
		AllowGPUUse: true,
	}

	// 1. Guest audio library list must inject _share_id
	rw := colabOneAudioShareCommand(wc, shareID, "audio.library.list", map[string]any{})
	if rw.Code != http.StatusOK || seenScopedShareID != shareID {
		t.Fatalf("audio.library.list status=%d shareID=%q want=%q body=%s", rw.Code, seenScopedShareID, shareID, rw.Body.String())
	}

	// 2. Host-only commands (Drive sync, remote cache inspect/clear) must be forbidden for guests
	for _, forbidden := range []string{"audio.library.drive.sync", "audio.extract.cache.status", "audio.extract.cache.clear"} {
		res := colabOneAudioShareCommand(wc, shareID, forbidden, map[string]any{})
		if res.Code != http.StatusForbidden {
			t.Fatalf("guest %s expected 403, got %d body=%s", forbidden, res.Code, res.Body.String())
		}
	}

	// 3. Importing an unowned output_id must be rejected (403)
	impRes := colabOneAudioShareCommand(wc, shareID, "audio.library.import_output", map[string]any{"output_id": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"})
	if impRes.Code != http.StatusForbidden {
		t.Fatalf("unowned output import expected 403, got %d: %s", impRes.Code, impRes.Body.String())
	}

	// 4. Probing an unowned media_input_id must be rejected (403)
	unownedProbe := colabOneAudioShareCommand(wc, shareID, "audio.extract.probe", map[string]any{"media_input_id": "cccccccccccccccccccccccccccccccc"})
	if unownedProbe.Code != http.StatusForbidden {
		t.Fatalf("unowned media probe expected 403, got %d: %s", unownedProbe.Code, unownedProbe.Body.String())
	}

	// 5. Uploading via init registers ownership, then probe succeeds with metered _share_task_id
	initRes := colabOneAudioShareCommand(wc, shareID, "audio.extract.upload.init", map[string]any{"filename": "clip.mp4", "total_size": 1024})
	if initRes.Code != http.StatusOK {
		t.Fatalf("upload.init expected 200, got %d: %s", initRes.Code, initRes.Body.String())
	}
	probeRes := colabOneAudioShareCommand(wc, shareID, "audio.extract.probe", map[string]any{"media_input_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"})
	if probeRes.Code != http.StatusOK || strings.TrimSpace(seenTaskID) == "" {
		t.Fatalf("owned media probe expected 200 with taskID, got %d taskID=%q body=%s", probeRes.Code, seenTaskID, probeRes.Body.String())
	}

	// 6. When share is paused, read-only audio library & capabilities succeed while uploads are blocked
	pausedRec := wc.workflowShares[shareID]
	pausedRec.Paused = true
	wc.workflowShares[shareID] = pausedRec
	if res := colabOneAudioShareCommand(wc, shareID, "audio.library.list", map[string]any{}); res.Code != http.StatusOK {
		t.Fatalf("paused read-only audio.library.list expected 200, got %d", res.Code)
	}
	if res := colabOneAudioShareCommand(wc, shareID, "audio.extract.capabilities", map[string]any{}); res.Code != http.StatusOK {
		t.Fatalf("paused read-only audio.extract.capabilities expected 200, got %d", res.Code)
	}
	if res := colabOneAudioShareCommand(wc, shareID, "audio.extract.upload.init", map[string]any{"filename": "x.mp4", "total_size": 100}); res.Code != http.StatusForbidden {
		t.Fatalf("paused upload.init expected 403, got %d", res.Code)
	}

	// 7. When AllowGPUUse is false, chunk upload init must be rejected (403)
	noGPURec := wc.workflowShares[shareID]
	noGPURec.Paused = false
	noGPURec.AllowGPUUse = false
	wc.workflowShares[shareID] = noGPURec
	if res := colabOneAudioShareCommand(wc, shareID, "audio.extract.upload.init", map[string]any{"filename": "x.mp4", "total_size": 100}); res.Code != http.StatusForbidden {
		t.Fatalf("upload.init with AllowGPUUse=false expected 403, got %d", res.Code)
	}
}
