package controller

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

func TestShareNotificationsIsolationMultiRecipientDispatchAndCleanup(t *testing.T) {
	const (
		shareA = "sharea123456"
		shareB = "shareb654321"
	)

	var (
		mu             sync.Mutex
		hostBarkHits   []map[string]any
		shareABarkHits []map[string]any
		shareATGHits   []map[string]any
		shareBBarkHits []map[string]any
	)

	hostBarkSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		mu.Lock()
		hostBarkHits = append(hostBarkHits, body)
		mu.Unlock()
		_, _ = w.Write([]byte(`{"code":200,"message":"ok"}`))
	}))
	defer hostBarkSrv.Close()

	shareABarkSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		mu.Lock()
		shareABarkHits = append(shareABarkHits, body)
		mu.Unlock()
		_, _ = w.Write([]byte(`{"code":200,"message":"ok"}`))
	}))
	defer shareABarkSrv.Close()

	shareATGSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		raw, _ := io.ReadAll(r.Body)
		var body map[string]any
		_ = json.Unmarshal(raw, &body)
		mu.Lock()
		shareATGHits = append(shareATGHits, body)
		mu.Unlock()
		_, _ = w.Write([]byte(`{"ok":true,"result":{"message_id":1}}`))
	}))
	defer shareATGSrv.Close()

	shareBBarkSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		mu.Lock()
		shareBBarkHits = append(shareBBarkHits, body)
		mu.Unlock()
		_, _ = w.Write([]byte(`{"code":200,"message":"ok"}`))
	}))
	defer shareBBarkSrv.Close()

	dir := t.TempDir()
	vault := NewColabOneMemoryVault()
	ctrl := NewColabOneController(ColabOneControllerConfig{
		Root:  dir,
		Vault: vault,
	})
	defer ctrl.Close()
	ctrl.shareNotifyAllowLoopbackForTest.Store(true)

	ctx := context.Background()

	// 1. Configure Host Admin Bark separately.
	if _, err := ctrl.Command(ctx, "notifications.save", map[string]any{
		"bark": map[string]any{
			"enabled":    true,
			"server_url": hostBarkSrv.URL,
			"device_key": "HostAdminSecretKey999",
		},
	}); err != nil {
		t.Fatalf("host notifications.save failed: %v", err)
	}

	// 2. Guest SSRF protection rejects loopback when _forbid_loopback=true.
	if _, err := ctrl.Command(ctx, "share.notifications.save", map[string]any{
		"_share_id":        shareA,
		"_forbid_loopback": true,
		"bark": map[string]any{
			"enabled":    true,
			"server_url": shareABarkSrv.URL,
			"device_key": "GuestAKey1",
		},
	}); err == nil {
		t.Fatalf("expected _forbid_loopback=true to block loopback Bark URL for guest share")
	}

	// 3. Configure shareA (en-US, 2 Bark keys + 2 Telegram UIDs) and shareB (zh-CN, 1 Bark key).
	savedA, err := ctrl.Command(ctx, "share.notifications.save", map[string]any{
		"_share_id":        shareA,
		"_forbid_loopback": false,
		"locale":           "en-US",
		"notify_gpu":       true,
		"notify_task":      true,
		"notify_alert":     true,
		"bark": map[string]any{
			"enabled":    true,
			"server_url": shareABarkSrv.URL,
			"device_key": "GuestAKeyOne111\nGuestAKeyTwo222",
		},
		"telegram": map[string]any{
			"enabled":            true,
			"bot_token":          "111222:AAH_ShareAToken_Secret",
			"chat_id":            "50001, -10050002",
			"api_base_url":       shareATGSrv.URL,
			"send_preview_image": false,
		},
	})
	if err != nil {
		t.Fatalf("shareA save failed: %v", err)
	}
	viewA := asMap(savedA)
	if asMap(viewA["bark"])["recipient_count"] != 2 || asMap(viewA["telegram"])["recipient_count"] != 2 {
		t.Fatalf("unexpected shareA view counts: %#v", viewA)
	}
	if asBool(asMap(viewA["system"])["enabled"]) {
		t.Fatalf("guest share system channel must stay disabled")
	}

	if _, err := ctrl.Command(ctx, "share.notifications.save", map[string]any{
		"_share_id":        shareB,
		"_forbid_loopback": false,
		"bark": map[string]any{
			"enabled":    true,
			"server_url": shareBBarkSrv.URL,
			"device_key": "GuestBKeyOnly999",
		},
	}); err != nil {
		t.Fatalf("shareB save failed: %v", err)
	}

	// Verify host admin settings were NOT touched by guest saves.
	hostCfg := ctrl.currentNotificationConfig()
	if hostCfg.Bark.DeviceKey != "HostAdminSecretKey999" || hostCfg.Bark.ServerURL != hostBarkSrv.URL {
		t.Fatalf("guest save mutated host admin config: %#v", hostCfg.Bark)
	}

	// 4. Test channel on shareA delivers to all recipients and rejects system channel.
	if _, err := ctrl.Command(ctx, "share.notifications.test", map[string]any{
		"_share_id":        shareA,
		"_forbid_loopback": false,
		"channel":          "system",
	}); err == nil {
		t.Fatalf("expected share.notifications.test to reject system channel")
	}
	if _, err := ctrl.Command(ctx, "share.notifications.test", map[string]any{
		"_share_id":        shareA,
		"_forbid_loopback": false,
		"channel":          "bark",
	}); err != nil {
		t.Fatalf("shareA bark test failed: %v", err)
	}
	mu.Lock()
	if len(shareABarkHits) != 2 || len(hostBarkHits) != 0 || len(shareBBarkHits) != 0 {
		t.Fatalf("unexpected test hits: shareA=%d host=%d shareB=%d", len(shareABarkHits), len(hostBarkHits), len(shareBBarkHits))
	}
	shareABarkHits = nil
	mu.Unlock()

	// 5. GPU allocated for shareA notifies shareA (2 Bark keys + 2 Telegram UIDs), NEVER shareB!
	ctrl.notifyShareGPUAllocated(shareA, "L4", "ep-share-a", 1, 25*time.Second)
	waitForCondition(t, 2*time.Second, func() bool {
		mu.Lock()
		defer mu.Unlock()
		return len(shareABarkHits) == 2 && len(shareATGHits) == 2
	}, "shareA GPU allocated fanout")

	mu.Lock()
	if !strings.Contains(asString(shareABarkHits[0]["title"]), "L4 GPU Ready") {
		t.Fatalf("expected shareA GPU allocated in en-US locale, got %#v", shareABarkHits[0])
	}
	if len(shareBBarkHits) != 0 {
		t.Fatalf("shareB must NOT receive shareA GPU events, got %d", len(shareBBarkHits))
	}
	shareABarkHits = nil
	shareATGHits = nil
	mu.Unlock()

	// 6. GPU allocation failure with host-private auth/proxy error sanitizes message for shareA!
	ctrl.notifyShareGPUAllocateFailed(shareA, "A100", errors.New("HTTP 401 invalid_grant for host@gmail.com via proxy 127.0.0.1:7890"), 2)
	waitForCondition(t, 2*time.Second, func() bool {
		mu.Lock()
		defer mu.Unlock()
		return len(shareABarkHits) == 2 && len(shareATGHits) == 2
	}, "shareA GPU allocate failed fanout")

	mu.Lock()
	failBody := asString(shareABarkHits[0]["body"])
	if strings.Contains(failBody, "host@gmail.com") || strings.Contains(failBody, "127.0.0.1") || strings.Contains(failBody, "invalid_grant") {
		t.Fatalf("guest GPU failure leaked host-private details: %q", failBody)
	}
	shareABarkHits = nil
	shareATGHits = nil
	mu.Unlock()

	// 7. Output ready for a shareA task notifies BOTH host (with 【外部】 prefix) AND shareA (clean en-US, NO 【外部】 prefix), NEVER shareB!
	ctrl.recordShareTaskOrigin("task-share-a-1", shareA, "Client A Link")
	ctrl.emitPendingNotifications([]pendingControllerNotification{
		{
			event: notifier.ColabOneNotificationEvent{
				ID:        "output-ready-task-share-a-1",
				Kind:      notifier.EventOutputReady,
				Category:  notifier.CategoryTask,
				Severity:  notifier.SeveritySuccess,
				DedupeKey: "output.ready:ep-share-a:task-share-a-1",
				Title:     "作品已生成：口播数字人",
				Body:      "生成完成",
				Locale:    "zh-CN",
			},
			taskID:          "task-share-a-1",
			outputIDs:       []string{"0123456789abcdef0123456789abcdef"},
			isExternalShare: true,
			shareID:         shareA,
			shareLabel:      "Client A Link",
			workflowName:    "Digital Human",
			outputCount:     2,
		},
	})
	waitForCondition(t, 2*time.Second, func() bool {
		mu.Lock()
		defer mu.Unlock()
		return len(hostBarkHits) == 1 && len(shareABarkHits) == 2 && len(shareATGHits) == 2
	}, "host + shareA task ready fanout")

	mu.Lock()
	if !strings.Contains(asString(hostBarkHits[0]["title"]), "【外部】") {
		t.Fatalf("expected host notification to carry external share prefix, got %q", asString(hostBarkHits[0]["title"]))
	}
	shareATitle := asString(shareABarkHits[0]["title"])
	if strings.Contains(shareATitle, "【外部】") || strings.Contains(shareATitle, "[External]") || !strings.Contains(shareATitle, "Output Ready: Digital Human") {
		t.Fatalf("expected clean guest en-US output title, got %q", shareATitle)
	}
	if len(shareBBarkHits) != 0 {
		t.Fatalf("shareB must NOT receive shareA task events, got %d", len(shareBBarkHits))
	}
	mu.Unlock()

	// 8. share.cleanup purges shareA vault notifications without touching host or shareB.
	if _, err := ctrl.Command(ctx, "share.cleanup", map[string]any{"_share_id": shareA}); err != nil {
		t.Fatalf("share.cleanup failed: %v", err)
	}
	if _, exists := vault.Get(shareNotificationsVaultKey(shareA)); exists {
		t.Fatalf("expected shareA notifications vault entry to be deleted on share.cleanup")
	}
	if _, exists := vault.Get(shareNotificationsVaultKey(shareB)); !exists {
		t.Fatalf("share.cleanup deleted unrelated shareB notifications")
	}
	if _, exists := vault.Get(colabOneVaultNotificationSecretsKey); !exists {
		t.Fatalf("share.cleanup deleted host notification secrets")
	}
}

func TestShareNotificationsFailClosedLoopbackAndEmailSanitization(t *testing.T) {
	dir := t.TempDir()
	vault := NewColabOneMemoryVault()
	ctrl := NewColabOneController(ColabOneControllerConfig{
		Root:  dir,
		Vault: vault,
	})
	defer ctrl.Close()

	// Without _forbid_loopback explicitly passed (and without test loopback bypass), save MUST fail closed.
	if _, err := ctrl.Command(context.Background(), "share.notifications.save", map[string]any{
		"_share_id": "shareclosed1",
		"bark": map[string]any{
			"enabled":    true,
			"server_url": "http://127.0.0.1:8080",
			"device_key": "Key123",
		},
	}); err == nil {
		t.Fatalf("expected share.notifications.save without _forbid_loopback to fail closed on loopback URL")
	}

	// sanitizeGuestGPUError must scrub host email and private IPs even without auth/proxy keywords.
	emailMsg := sanitizeGuestGPUError(errors.New("compute quota failed for owner.admin@gmail.com"), "en-US")
	if strings.Contains(emailMsg, "owner.admin@gmail.com") {
		t.Fatalf("sanitizeGuestGPUError leaked host email: %q", emailMsg)
	}
	ipMsg := sanitizeGuestGPUError(errors.New("dial tcp 192.168.1.50:7890: connection refused"), "zh-CN")
	if strings.Contains(ipMsg, "192.168.1.50") || strings.Contains(ipMsg, "dial tcp") {
		t.Fatalf("sanitizeGuestGPUError leaked private LAN address: %q", ipMsg)
	}
}
