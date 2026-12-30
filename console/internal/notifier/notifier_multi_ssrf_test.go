package notifier

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
)

func TestMultiRecipientBarkAndTelegramDeliveryAndRedaction(t *testing.T) {
	var (
		mu             sync.Mutex
		barkS1Keys     []string
		barkS2Keys     []string
		tgPhotoChatIDs []string
		failSecondKey  atomic.Bool
		failSecondChat atomic.Bool
	)

	barkServer1 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		key, _ := body["device_key"].(string)
		mu.Lock()
		barkS1Keys = append(barkS1Keys, key)
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"message":"success"}`))
	}))
	defer barkServer1.Close()

	barkServer2 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		key, _ := body["device_key"].(string)
		mu.Lock()
		barkS2Keys = append(barkS2Keys, key)
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if failSecondKey.Load() {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"code":400,"message":"bad key ` + key + `"}`))
			return
		}
		_, _ = w.Write([]byte(`{"code":200,"message":"success"}`))
	}))
	defer barkServer2.Close()

	tgServer := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = r.ParseMultipartForm(4 << 20)
		chatID := r.FormValue("chat_id")
		if chatID == "" {
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			chatID, _ = body["chat_id"].(string)
		}
		mu.Lock()
		tgPhotoChatIDs = append(tgPhotoChatIDs, chatID)
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if failSecondChat.Load() && chatID == "-100998877" {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"ok":false,"error_code":400,"description":"chat not found"}`))
			return
		}
		_, _ = w.Write([]byte(`{"ok":true,"result":{"message_id":1}}`))
	}))
	defer tgServer.Close()

	const (
		key1 = "BarkSecretKeyAlpha111"
		key2 = "BarkSecretKeyBeta222"
		key3 = "BarkSecretKeyGamma333"
		tok  = "123456:AAH_MultiRecipientToken_XYZ"
	)

	cfg, err := ApplyPatch(DefaultConfig(), map[string]any{
		"bark": map[string]any{
			"enabled":    true,
			"server_url": barkServer1.URL,
			"device_key": key1 + "\n" + barkServer2.URL + "/" + key2 + ", " + key3 + ", " + key1,
		},
		"telegram": map[string]any{
			"enabled":            true,
			"bot_token":          tok,
			"chat_id":            "10001\n-100998877, 10001",
			"api_base_url":       tgServer.URL,
			"send_preview_image": true,
		},
	})
	if err != nil {
		t.Fatalf("ApplyPatch multi-recipient failed: %v", err)
	}

	view := cfg.PublicView(false)
	barkView := view["bark"].(map[string]any)
	if barkView["recipient_count"] != 3 {
		t.Fatalf("expected bark recipient_count=3, got %#v", barkView["recipient_count"])
	}
	maskedBark := barkView["masked_device_key"].(string)
	for _, secret := range []string{key1, key2, key3} {
		if strings.Contains(maskedBark, secret) {
			t.Fatalf("masked_device_key leaked raw secret %q: %q", secret, maskedBark)
		}
	}
	tgView := view["telegram"].(map[string]any)
	if tgView["recipient_count"] != 2 || tgView["chat_id"] != "10001, -100998877" {
		t.Fatalf("unexpected telegram public view: %#v", tgView)
	}

	n := NewColabOneNotifier(ColabOneNotifierConfig{
		ConfigProvider:  func() ColabOneNotificationConfig { return cfg },
		IsWindowFocused: func() bool { return false },
	})
	defer n.Close()

	ev := ColabOneNotificationEvent{
		Kind:       EventOutputReady,
		Category:   CategoryTask,
		Severity:   SeveritySuccess,
		Title:      "Multi Recipient Test",
		Body:       "Testing multi-recipient fanout",
		ImageBytes: makeTestPNG(t, 16, 16),
		ImageMime:  "image/png",
		IsTest:     true,
	}
	res := n.DispatchSync(context.Background(), ev)
	if res[ChannelBark] != nil || res[ChannelTelegram] != nil {
		t.Fatalf("expected both multi-recipient channels to succeed, got %#v", res)
	}

	mu.Lock()
	gotS1 := append([]string(nil), barkS1Keys...)
	gotS2 := append([]string(nil), barkS2Keys...)
	gotTG := append([]string(nil), tgPhotoChatIDs...)
	mu.Unlock()
	slices.Sort(gotS1)
	slices.Sort(gotTG)
	if len(gotS1) != 2 || gotS1[0] != key1 || gotS1[1] != key3 {
		t.Fatalf("expected server1 keys [%s, %s], got %#v", key1, key3, gotS1)
	}
	if len(gotS2) != 1 || gotS2[0] != key2 {
		t.Fatalf("expected server2 keys [%s], got %#v", key2, gotS2)
	}
	if len(gotTG) != 2 || gotTG[0] != "-100998877" || gotTG[1] != "10001" {
		t.Fatalf("expected telegram chats [-100998877, 10001], got %#v", gotTG)
	}

	// Partial failure still delivers to healthy recipients and redacts secrets.
	failSecondKey.Store(true)
	failSecondChat.Store(true)
	res2 := n.DispatchSync(context.Background(), ev)
	if res2[ChannelBark] == nil || !strings.Contains(res2[ChannelBark].Error(), "1/3") {
		t.Fatalf("expected partial bark failure summary (1/3), got %v", res2[ChannelBark])
	}
	if strings.Contains(res2[ChannelBark].Error(), key2) {
		t.Fatalf("bark error leaked secret key: %v", res2[ChannelBark])
	}
	if res2[ChannelTelegram] == nil || !strings.Contains(res2[ChannelTelegram].Error(), "1/2") {
		t.Fatalf("expected partial telegram failure summary (1/2), got %v", res2[ChannelTelegram])
	}
	if strings.Contains(res2[ChannelTelegram].Error(), tok) {
		t.Fatalf("telegram error leaked bot token: %v", res2[ChannelTelegram])
	}

	// Enforce max recipient cap.
	var tooMany []string
	for i := 0; i < COLABONE_MAX_NOTIFICATION_RECIPIENTS+1; i++ {
		tooMany = append(tooMany, "KeyCapTest"+string(rune('A'+i)))
	}
	if _, err := ApplyPatch(DefaultConfig(), map[string]any{
		"bark": map[string]any{"device_key": strings.Join(tooMany, ",")},
	}); err == nil {
		t.Fatalf("expected bark recipient cap error")
	}
	if _, err := ApplyPatch(DefaultConfig(), map[string]any{
		"telegram": map[string]any{"chat_id": strings.Join(tooMany, ",")},
	}); err == nil {
		t.Fatalf("expected telegram recipient cap error")
	}
}

func TestGuestSSRFGuardAndRemoteOnlyIsolation(t *testing.T) {
	opts := ColabOnePatchOptions{
		ForbidPrivateEndpoints: true,
		RemoteOnly:             true,
	}

	blockedPayloads := []map[string]any{
		{"bark": map[string]any{"server_url": "http://127.0.0.1:8080", "device_key": "MyKey123", "enabled": true}},
		{"bark": map[string]any{"device_key": "https://api.day.app/GoodKey, http://192.168.1.10:8080/LanKey", "enabled": true}},
		{"bark": map[string]any{"device_key": "http://169.254.169.254/MetaKey", "enabled": true}},
		{"bark": map[string]any{"server_url": "http://localhost:8080", "device_key": "LocalKey", "enabled": true}},
		{"telegram": map[string]any{"bot_token": "123456:AAH_ValidToken_Test", "chat_id": "1001", "api_base_url": "http://127.0.0.1:9999", "enabled": true}},
		{"telegram": map[string]any{"bot_token": "123456:AAH_ValidToken_Test", "chat_id": "1001", "proxy_url": "http://127.0.0.1:7890", "enabled": true}},
		{"email": map[string]any{"smtp_host": "127.0.0.1", "smtp_port": 2525, "security": "none", "from_address": "a@example.com", "to_addresses": "b@example.com", "enabled": true}},
		{"email": map[string]any{"smtp_host": "localhost", "smtp_port": 2525, "security": "none", "from_address": "a@example.com", "to_addresses": "b@example.com", "enabled": true}},
		{"email": map[string]any{"smtp_host": "10.0.0.5", "smtp_port": 587, "security": "starttls", "from_address": "a@example.com", "to_addresses": "b@example.com", "enabled": true}},
	}
	for i, payload := range blockedPayloads {
		if _, err := ApplyPatchWithOptions(DefaultConfig(), payload, opts); err == nil {
			t.Fatalf("case %d: expected guest SSRF validation error for %#v", i, payload)
		}
	}

	// RemoteOnly must force System.Enabled=false even if caller passes system.enabled=true.
	guestCfg, err := ApplyPatchWithOptions(DefaultConfig(), map[string]any{
		"system": map[string]any{"enabled": true},
		"bark":   map[string]any{"device_key": "PublicGuestKey123", "enabled": true},
	}, opts)
	if err != nil {
		t.Fatalf("unexpected error saving public guest bark config: %v", err)
	}
	if guestCfg.System.Enabled {
		t.Fatalf("expected RemoteOnly patch to keep System.Enabled=false")
	}

	// TestChannelWithConfig must reject system channel when RemoteOnly=true and block loopback when ForbidPrivateEndpoints=true.
	var sysCalls atomic.Int32
	n := NewColabOneNotifier(ColabOneNotifierConfig{
		ConfigProvider: func() ColabOneNotificationConfig {
			return DefaultConfig()
		},
		IsWindowFocused: func() bool { return true }, // Host desktop focused
		SystemSupported: func() bool { return true },
		SystemSender: func(_ context.Context, _ ColabOneSystemNotificationRequest) error {
			sysCalls.Add(1)
			return nil
		},
	})
	defer n.Close()

	if err := n.TestChannelWithConfig(context.Background(), guestCfg, ChannelSystem, "zh-CN", ColabOneDispatchOptions{RemoteOnly: true}); err == nil {
		t.Fatalf("expected ChannelSystem to be rejected in RemoteOnly mode")
	}
	loopbackServer := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{"code":200,"message":"ok"}`))
	}))
	defer loopbackServer.Close()

	guestLoopbackCfg := DefaultConfig()
	guestLoopbackCfg.System.Enabled = true
	guestLoopbackCfg.Bark.Enabled = true
	guestLoopbackCfg.Bark.ServerURL = loopbackServer.URL
	guestLoopbackCfg.Bark.DeviceKey = "GuestLoopKey123"
	guestLoopbackCfg.RemoteOnlyWhenUnfocused = true

	// With ForbidPrivateEndpoints=true, loopback delivery must fail.
	if err := n.TestChannelWithConfig(context.Background(), guestLoopbackCfg, ChannelBark, "zh-CN", ColabOneDispatchOptions{
		RemoteOnly:             true,
		ForbidPrivateEndpoints: true,
	}); err == nil {
		t.Fatalf("expected ForbidPrivateEndpoints=true to reject loopback Bark server at send time")
	}

	// With ForbidPrivateEndpoints=false (test mode) and RemoteOnly=true, delivery succeeds even while host window is focused, and NEVER triggers host SystemSender.
	res := n.DispatchSyncWithConfig(context.Background(), guestLoopbackCfg, ColabOneNotificationEvent{
		Kind:     EventGPUAllocated,
		Category: CategoryGPU,
		Severity: SeveritySuccess,
		Title:    "Guest GPU Ready",
		Body:     "Ready",
	}, ColabOneDispatchOptions{
		RemoteOnly:             true,
		ForbidPrivateEndpoints: false,
	})
	if res[ChannelBark] != nil {
		t.Fatalf("expected guest remote delivery to succeed even when host window is focused, got %#v", res)
	}
	if _, hasSys := res[ChannelSystem]; hasSys || sysCalls.Load() != 0 {
		t.Fatalf("expected RemoteOnly dispatch to skip host System channel completely (sysCalls=%d res=%#v)", sysCalls.Load(), res)
	}
}

func TestSSRFRejectsSingleLabelHostAndEmailCapAndDelimiterOnlyBark(t *testing.T) {
	opts := ColabOnePatchOptions{ForbidPrivateEndpoints: true, RemoteOnly: true}
	if _, err := ApplyPatchWithOptions(DefaultConfig(), map[string]any{
		"bark": map[string]any{
			"enabled":    true,
			"server_url": "http://metadata",
			"device_key": "Key123",
		},
	}, opts); err == nil {
		t.Fatalf("expected single-label host 'metadata' to be rejected")
	}
	if _, err := ApplyPatchWithOptions(DefaultConfig(), map[string]any{
		"bark": map[string]any{
			"device_key": ", , ;",
		},
	}, opts); err == nil {
		t.Fatalf("expected delimiter-only Bark device_key to be rejected")
	}
	manyEmails := make([]string, 0, COLABONE_MAX_NOTIFICATION_RECIPIENTS+1)
	for i := 0; i < COLABONE_MAX_NOTIFICATION_RECIPIENTS+1; i++ {
		manyEmails = append(manyEmails, "user"+string(rune('a'+i%26))+string(rune('0'+i/26))+"@example.com")
	}
	if _, err := ApplyPatchWithOptions(DefaultConfig(), map[string]any{
		"email": map[string]any{
			"smtp_host":    "smtp.example.com",
			"smtp_port":    465,
			"security":     "tls",
			"username":     "sender@example.com",
			"from_address": "sender@example.com",
			"to_addresses": strings.Join(manyEmails, ", "),
		},
	}, opts); err == nil {
		t.Fatalf("expected > %d email recipients to be rejected", COLABONE_MAX_NOTIFICATION_RECIPIENTS)
	}
}

func TestSSRFBlocksNonGlobalIPv6AndTransitionPrefixes(t *testing.T) {
	blockedIPs := []string{
		"64:ff9b::127.0.0.1",
		"64:ff9b:1::1",
		"2002:7f00:1::1",
		"2001::1",
		"2001:10::1",
		"2001:20::1",
		"fec0::1",
		"::ffff:0:127.0.0.1",
		"::ffff:127.0.0.1",
		"0.0.0.1",
		"240.0.0.1",
		"fe80::1%eth0",
	}
	for _, raw := range blockedIPs {
		addr := netip.MustParseAddr(raw)
		if colabOneIsPublicNotificationIP(addr) {
			t.Fatalf("expected %s to be rejected by colabOneIsPublicNotificationIP", raw)
		}
	}

	publicIPs := []string{"1.1.1.1", "8.8.8.8", "2606:4700:4700::1111"}
	for _, raw := range publicIPs {
		addr := netip.MustParseAddr(raw)
		if !colabOneIsPublicNotificationIP(addr) {
			t.Fatalf("expected public IP %s to be accepted", raw)
		}
	}

	opts := ColabOnePatchOptions{ForbidPrivateEndpoints: true, RemoteOnly: true}
	for _, host := range []string{"[64:ff9b:1::1]", "[2002:7f00:1::1]", "[2001::1]", "[2001:10::1]", "[2001:20::1]", "[fec0::1]", "[::ffff:0:127.0.0.1]"} {
		if _, err := ApplyPatchWithOptions(DefaultConfig(), map[string]any{
			"bark": map[string]any{
				"enabled":    true,
				"server_url": "https://" + host,
				"device_key": "Key123",
			},
		}, opts); err == nil {
			t.Fatalf("expected guest SSRF guard to reject Bark server %s", host)
		}
	}
}
