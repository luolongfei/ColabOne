package provider

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestColabOneReleaseRPCDetailWhitelist(t *testing.T) {
	body := map[string]any{"release_mode": "cu_limit", "idle_minutes": 0, "deadline": 1796437000.0, "token": "secret-token", "prompt": "private prompt"}
	detail := colabOneReleaseRPCDetail("configure", body, map[string]any{"guard_config_persisted": false, "server_time": 1796393000.0})
	if !strings.Contains(detail, "1796437000") || !strings.Contains(detail, `"guard_config_persisted":false`) || !strings.Contains(detail, "1796393000") || strings.Contains(detail, "secret") || strings.Contains(detail, "prompt") {
		t.Fatalf("unsafe or incomplete policy diagnostic: %s", detail)
	}
	runtime := map[string]any{"release_mode": "cu_limit", "state": "releasing", "release_reason": "deadline", "deadline": 1796437000.0, "idle_minutes": 0,
		"idle": map[string]any{"server_time": 1796437001.25, "idle_seconds": 25.0, "remaining_seconds": 0}, "token": "secret-token", "tasks": []any{"private prompt"}}
	detail = colabOneReleaseRPCDetail("snapshot", nil, map[string]any{"runtime": runtime})
	if !strings.Contains(detail, `"release_reason":"deadline"`) || !strings.Contains(detail, `"server_time":`) || strings.Contains(detail, "secret") || strings.Contains(detail, "prompt") || len(detail) > 320 || !json.Valid([]byte(detail)) {
		t.Fatalf("unsafe, truncated or incomplete snapshot diagnostic: %s", detail)
	}
	for _, path := range []string{"public-api/start", "chat", "models"} {
		if got := colabOneReleaseRPCDetail(path, body, runtime); got != "" {
			t.Fatalf("unrelated RPC %s leaked diagnostic: %s", path, got)
		}
	}
	if got := colabOneReleaseRPCDetail("configure", map[string]any{"release_mode": "secret-token", "deadline": "secret-token"}, nil); got != "" {
		t.Fatalf("unexpected field types leaked: %s", got)
	}
	runtime["tasks"] = []any{map[string]any{"state": "running", "prompt": "private"}, map[string]any{"state": "completed"}}
	runtime["public_api"] = map[string]any{"recent_requests": []any{map[string]any{"state": "running", "url": "secret-token"}, map[string]any{"state": "failed"}}}
	for _, path := range []string{"snapshot", "status"} {
		var result any = runtime
		if path == "snapshot" {
			result = map[string]any{"runtime": runtime}
		}
		detail := colabOneReleaseRPCDetail(path, nil, result)
		if !strings.Contains(detail, `"tasks_running":1`) || !strings.Contains(detail, `"api_recent_running":1`) || strings.Contains(detail, "private") || strings.Contains(detail, "secret") || len(detail) > 320 {
			t.Fatalf("unsafe or incomplete background work counts: %s", detail)
		}
	}
}
