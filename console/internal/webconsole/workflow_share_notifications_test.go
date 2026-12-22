package webconsole

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

func TestWorkflowShareNotificationsBridgeIsolationAndSecurity(t *testing.T) {
	var (
		mu    sync.Mutex
		calls []struct {
			action  string
			payload map[string]any
		}
	)
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			copied := make(map[string]any, len(payload))
			for k, v := range payload {
				copied[k] = v
			}
			calls = append(calls, struct {
				action  string
				payload map[string]any
			}{action: action, payload: copied})
			mu.Unlock()
			switch action {
			case "snapshot":
				return mustJSONString(t, map[string]any{
					"runtime": map[string]any{"state": "stopped"},
					"workflows": []any{
						map[string]any{"id": "wf-demo", "name": "Demo", "source": "builtin"},
					},
					"settings": map[string]any{},
				}), nil
			case "share.notifications.get", "share.notifications.save":
				return `{"notify_gpu":true,"notify_task":true,"notify_alert":true,"locale":"zh-CN","system":{"enabled":false,"supported":false},"bark":{"enabled":true,"configured":true,"recipient_count":2,"server_url":"https://api.day.app","has_device_key":true,"masked_device_key":"ab****11, cd****22"},"telegram":{"enabled":false,"configured":false,"recipient_count":0},"email":{"enabled":false,"configured":false,"recipient_count":0}}`, nil
			case "share.notifications.test":
				return `{"ok":true,"channel":"bark"}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:  boolPtr(true),
		BindMode: strPtr("loopback"),
		Port:     intPtr(reserveFreePort(t)),
	}); err != nil {
		t.Fatalf("enable webconsole: %v", err)
	}
	host := strings.TrimPrefix(wc.State().LocalURL, "http://")
	passcode, _ := wc.Passcode()
	hostCookie := loginForCookie(t, wc.Handler(), host, passcode, nil)

	created, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Guest Notify Test",
		WorkflowIDs: []string{"wf-demo"},
		TTLMode:     "24h",
	})
	if err != nil {
		t.Fatalf("CreateWorkflowShare failed: %v", err)
	}
	shareCookie := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, created.LocalURL))

	// 0. Host /api/command MUST block share.notifications.* so host web console cannot tamper with share configs.
	for _, action := range []string{"share.notifications.get", "share.notifications.save", "share.notifications.test"} {
		req := httptest.NewRequest(http.MethodPost, "http://"+host+"/api/command", strings.NewReader(`{"action":"`+action+`","payload":{}}`))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set(ClientHeaderName, ClientHeaderValue)
		req.AddCookie(hostCookie)
		rr := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rr, req)
		if rr.Code != http.StatusForbidden {
			t.Fatalf("host /api/command %s expected 403, got %d", action, rr.Code)
		}
	}

	// 1. /api/share/snapshot includes guest notifications public view (and injected authenticated _share_id).
	snapReq := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
	snapReq.AddCookie(shareCookie)
	snapRR := httptest.NewRecorder()
	wc.Handler().ServeHTTP(snapRR, snapReq)
	if snapRR.Code != http.StatusOK {
		t.Fatalf("expected 200 for /api/share/snapshot, got %d: %s", snapRR.Code, snapRR.Body.String())
	}
	var snap map[string]any
	if err := json.Unmarshal(snapRR.Body.Bytes(), &snap); err != nil {
		t.Fatalf("decode snapshot: %v", err)
	}
	notifSnap := shareAsMap(snap["notifications"])
	if shareAsMap(notifSnap["bark"])["recipient_count"] != float64(2) {
		t.Fatalf("expected bark recipient_count=2 in guest snapshot, got %#v", notifSnap)
	}

	// 2. Guest save strips spoofed _share_id / _forbid_loopback and injects authenticated shareID + _forbid_loopback=true.
	saveRR := doShareCommand(t, wc.Handler(), host, shareCookie, "share.notifications.save", map[string]any{
		"_share_id":        "spoofed00000",
		"_forbid_loopback": false,
		"bark": map[string]any{
			"enabled":    true,
			"device_key": "Key1, Key2",
		},
	}, nil)
	if saveRR.Code != http.StatusOK {
		t.Fatalf("expected 200 for share.notifications.save, got %d: %s", saveRR.Code, saveRR.Body.String())
	}

	mu.Lock()
	last := calls[len(calls)-1]
	mu.Unlock()
	if last.action != "share.notifications.save" || last.payload["_share_id"] != created.ID || last.payload["_forbid_loopback"] != true {
		t.Fatalf("expected authenticated _share_id=%s and _forbid_loopback=true, got %#v", created.ID, last)
	}

	// 3. share.notifications.test rejects channel=system at the HTTP edge.
	badTestRR := doShareCommand(t, wc.Handler(), host, shareCookie, "share.notifications.test", map[string]any{
		"channel": "system",
	}, nil)
	if badTestRR.Code != http.StatusBadRequest {
		t.Fatalf("expected 400 when guest tests system channel, got %d: %s", badTestRR.Code, badTestRR.Body.String())
	}

	// 4. share.notifications.test accepts channel=bark.
	okTestRR := doShareCommand(t, wc.Handler(), host, shareCookie, "share.notifications.test", map[string]any{
		"channel": "bark",
	}, nil)
	if okTestRR.Code != http.StatusOK {
		t.Fatalf("expected 200 when guest tests bark channel, got %d: %s", okTestRR.Code, okTestRR.Body.String())
	}
}
