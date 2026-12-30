package webconsole

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestWorkflowShareRealIPCloudflareAndAntiSpoofing(t *testing.T) {
	// 1. When trustProxyHeaders=true (PublicOrigin configured):
	// Loopback, RFC1918 LAN, Docker bridge, and CGNAT reverse proxies are trusted.
	for _, proxyAddr := range []string{
		"127.0.0.1:41234",
		"[::1]:41234",
		"192.168.1.10:50000",
		"172.17.0.2:50000",
		"10.0.0.5:50000",
		"100.64.10.2:50000",
	} {
		req := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
		req.RemoteAddr = proxyAddr
		req.Header.Set("CF-Connecting-IP", "203.0.113.42")
		req.Header.Set("CF-IPCountry", "us")
		req.Header.Set("X-Forwarded-For", "198.51.100.7, 203.0.113.42")

		info := resolveClientIPInfoWithTrust(req, true)
		if info.IP != "203.0.113.42" || info.Source != "cf-connecting-ip" || info.Country != "US" || !info.ViaProxy {
			t.Fatalf("proxy %s: expected CF-Connecting-IP 203.0.113.42/US, got %+v", proxyAddr, info)
		}
	}

	// 2. Fallback precedence: True-Client-IP > X-Forwarded-For (rightmost non-proxy hop).
	reqTC := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
	reqTC.RemoteAddr = "172.17.0.2:50000"
	reqTC.Header.Set("True-Client-IP", "2001:db8::9")
	reqTC.Header.Set("X-Forwarded-For", "198.51.100.8")
	infoTC := resolveClientIPInfoWithTrust(reqTC, true)
	if infoTC.IP != "2001:db8::9" || infoTC.Source != "true-client-ip" {
		t.Fatalf("expected True-Client-IP 2001:db8::9, got %+v", infoTC)
	}

	reqXFF := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
	reqXFF.RemoteAddr = "192.168.1.2:50000"
	// Attacker spoofed 1.2.3.4 on the left; edge appended real client 198.51.100.25 and LAN hop 10.0.0.3.
	reqXFF.Header.Set("X-Forwarded-For", "1.2.3.4, 198.51.100.25, 10.0.0.3")
	infoXFF := resolveClientIPInfoWithTrust(reqXFF, true)
	if infoXFF.IP != "198.51.100.25" || infoXFF.Source != "x-forwarded-for" {
		t.Fatalf("expected rightmost non-proxy XFF 198.51.100.25, got %+v", infoXFF)
	}

	// 3. Anti-spoofing: when trustProxyHeaders=false (no PublicOrigin), ignore forwarded headers even from loopback/LAN.
	reqNoOrigin := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/share", nil)
	reqNoOrigin.RemoteAddr = "192.168.50.99:43210"
	reqNoOrigin.Header.Set("CF-Connecting-IP", "203.0.113.77")
	reqNoOrigin.Header.Set("CF-IPCountry", "JP")
	infoNoOrigin := resolveClientIPInfoWithTrust(reqNoOrigin, false)
	if infoNoOrigin.IP != "192.168.50.99" || infoNoOrigin.Source != "remote-addr" || infoNoOrigin.Country != "" {
		t.Fatalf("expected forwarded headers ignored when PublicOrigin unset, got %+v", infoNoOrigin)
	}

	// 4. Anti-spoofing: direct public peer MUST NOT spoof CF-Connecting-IP even when PublicOrigin is set.
	reqPublic := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
	reqPublic.RemoteAddr = "198.51.100.9:51111"
	reqPublic.Header.Set("CF-Connecting-IP", "203.0.113.88")
	reqPublic.Header.Set("CF-IPCountry", "SG")
	infoPublic := resolveClientIPInfoWithTrust(reqPublic, true)
	if infoPublic.IP != "198.51.100.9" || infoPublic.Source != "remote-addr" || infoPublic.Country != "" {
		t.Fatalf("expected direct public peer headers ignored, got %+v", infoPublic)
	}
}

func TestWorkflowSharePresenceKickBlockIPAndPersistentAuditLogs(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 8, 1, 10, 0, 0, 0, time.UTC))

	var mu sync.Mutex
	var bridgeCalls []string

	mockSnapshot := `{
		"runtime":{"state":"ready"},
		"workflows":[{"id":"fashion-tryon-h3","name":"Fashion Studio","fields":[{"key":"pipeline.tryon_engine","field_type":"select","options":["minimax_h3","flux2_dev"]}]}],
		"comfy_outputs":[]
	}`

	newWC := func() *ColabOneWebConsole {
		wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
			ConfigDir:  dir,
			Vault:      vault,
			FrontendFS: sampleFrontendFS,
			AppVersion: "2.0.0",
			Now:        clock.Now,
			FetchSnapshot: func(ctx context.Context) (string, error) {
				return mockSnapshot, nil
			},
			CallBridge: func(ctx context.Context, action string, payload map[string]any) (string, error) {
				mu.Lock()
				bridgeCalls = append(bridgeCalls, action)
				mu.Unlock()
				if action == "snapshot" {
					return mockSnapshot, nil
				}
				if action == "comfyui.run" {
					return `{"ok":true,"task":{"id":"task-run-1","state":"running"}}`, nil
				}
				return `{"ok":true}`, nil
			},
		})
		return wc
	}

	wc := newWC()
	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:      boolPtr(true),
		Port:         intPtr(port),
		PublicOrigin: strPtr("https://share.example.com"),
	}); err != nil {
		wc.Close()
		t.Fatalf("enable webconsole: %v", err)
	}
	h := wc.Handler()

	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Observability Share",
		Title:       "Guest Studio",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     WorkflowShareTTL24h,
	})
	if err != nil {
		wc.Close()
		t.Fatalf("create share: %v", err)
	}
	shareKey := extractShareKeyFromURL(t, share.URL)

	activateFromCF := func(cfIP, country, ua string) *http.Cookie {
		t.Helper()
		req := httptest.NewRequest(http.MethodGet, "https://share.example.com/share?k="+url.QueryEscape(shareKey), nil)
		req.Host = "share.example.com"
		req.RemoteAddr = "172.17.0.2:44321"
		req.Header.Set("X-Forwarded-Proto", "https")
		req.Header.Set("CF-Connecting-IP", cfIP)
		req.Header.Set("CF-IPCountry", country)
		req.Header.Set("User-Agent", ua)
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, req)
		if rec.Code != http.StatusFound {
			t.Fatalf("activate from %s failed: status=%d body=%s", cfIP, rec.Code, rec.Body.String())
		}
		for _, c := range rec.Result().Cookies() {
			if c.Name == WorkflowShareCookieName {
				return c
			}
		}
		t.Fatalf("missing workflow share cookie for %s", cfIP)
		return nil
	}

	pollSnapshot := func(cookie *http.Cookie, cfIP, country string) *httptest.ResponseRecorder {
		req := httptest.NewRequest(http.MethodGet, "https://share.example.com/api/share/snapshot", nil)
		req.Host = "share.example.com"
		req.RemoteAddr = "172.17.0.2:44322"
		req.Header.Set("X-Forwarded-Proto", "https")
		req.Header.Set("CF-Connecting-IP", cfIP)
		req.Header.Set("CF-IPCountry", country)
		req.Header.Set(ClientHeaderName, WorkflowShareClientHeaderValue)
		req.AddCookie(cookie)
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, req)
		return rec
	}

	// Visitor A (203.0.113.10, JP, Chrome macOS) & Visitor B (198.51.100.20, US, Safari iPhone) sign in.
	cookieA := activateFromCF("203.0.113.10", "JP", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/126.0 Safari/537.36")
	cookieB := activateFromCF("198.51.100.20", "US", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Version/17.0 Mobile Safari/604.1")

	// Both are online right after login.
	listState := wc.WorkflowSharesState()
	if listState.TotalOnlineSessions != 2 || listState.TotalOnlineUniqueIPs != 2 {
		t.Fatalf("expected 2 online sessions & 2 unique IPs, got %+v", listState)
	}

	// Visitor A runs a workflow; Visitor A polls snapshot multiple times (polls MUST NOT pollute audit logs).
	runBody, _ := json.Marshal(map[string]any{
		"action": "comfyui.run",
		"payload": map[string]any{
			"workflow_id": "fashion-tryon-h3",
			"overrides":   map[string]any{"pipeline.tryon_engine": "minimax_h3"},
		},
	})
	runReq := httptest.NewRequest(http.MethodPost, "https://share.example.com/api/share/command", bytes.NewReader(runBody))
	runReq.Host = "share.example.com"
	runReq.RemoteAddr = "172.17.0.2:44323"
	runReq.Header.Set("X-Forwarded-Proto", "https")
	runReq.Header.Set("CF-Connecting-IP", "203.0.113.10")
	runReq.Header.Set("CF-IPCountry", "JP")
	runReq.Header.Set("Content-Type", "application/json")
	runReq.Header.Set(ClientHeaderName, WorkflowShareClientHeaderValue)
	runReq.AddCookie(cookieA)
	runRec := httptest.NewRecorder()
	h.ServeHTTP(runRec, runReq)
	if runRec.Code != http.StatusOK {
		t.Fatalf("guest comfyui.run failed: %d %s", runRec.Code, runRec.Body.String())
	}

	// Advance 20 seconds (> 15s online window): only Visitor A polls snapshot -> A stays online, B becomes offline.
	clock.Advance(20 * time.Second)
	for i := 0; i < 3; i++ {
		snapRec := pollSnapshot(cookieA, "203.0.113.10", "JP")
		if snapRec.Code != http.StatusOK {
			t.Fatalf("snapshot poll %d failed: %d", i, snapRec.Code)
		}
	}

	detail, err := wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil {
		wc.Close()
		t.Fatalf("WorkflowShareDetail failed: %v", err)
	}
	if detail.Share.OnlineSessions != 1 || detail.Share.ActiveSessions != 2 {
		t.Fatalf("expected 1 online / 2 active sessions, got online=%d active=%d", detail.Share.OnlineSessions, detail.Share.ActiveSessions)
	}
	if len(detail.Sessions) != 2 {
		t.Fatalf("expected 2 session views, got %d", len(detail.Sessions))
	}

	var sidA, sidB string
	for _, s := range detail.Sessions {
		switch s.ClientIP {
		case "203.0.113.10":
			sidA = s.SessionID
			if !s.Online || s.Country != "JP" || s.IPSource != "cf-connecting-ip" || !strings.Contains(s.Device, "Chrome") {
				t.Fatalf("unexpected session A view: %+v", s)
			}
		case "198.51.100.20":
			sidB = s.SessionID
			if s.Online || s.Country != "US" || !strings.Contains(s.Device, "iPhone") {
				t.Fatalf("unexpected session B view: %+v", s)
			}
		}
	}
	if sidA == "" || sidB == "" {
		t.Fatalf("missing resolved session IDs: sidA=%q sidB=%q", sidA, sidB)
	}

	// Kick ONLY session B -> session A MUST remain valid, session B MUST get 401.
	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action:    "kick_session",
		SessionID: sidB,
	}); err != nil {
		wc.Close()
		t.Fatalf("kick_session failed: %v", err)
	}
	if rec := pollSnapshot(cookieB, "198.51.100.20", "US"); rec.Code != http.StatusUnauthorized {
		t.Fatalf("kicked session B expected 401, got %d", rec.Code)
	}
	if rec := pollSnapshot(cookieA, "203.0.113.10", "JP"); rec.Code != http.StatusOK {
		t.Fatalf("unkicked session A expected 200, got %d", rec.Code)
	}

	// Block IP 203.0.113.10 -> immediately disconnects session A (next poll returns 401),
	// rejects /share?k=... with 403, rejects an active session roaming onto the blocked IP with 403,
	// and NEVER burns a single-use link!
	cookieC := activateFromCF("198.51.100.30", "DE", "Mozilla/5.0 Firefox/128.0")
	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action: "block_ip",
		IP:     "203.0.113.10",
		Reason: "abusive traffic",
	}); err != nil {
		wc.Close()
		t.Fatalf("block_ip failed: %v", err)
	}
	if rec := pollSnapshot(cookieA, "203.0.113.10", "JP"); rec.Code != http.StatusUnauthorized {
		t.Fatalf("immediately disconnected session A expected 401, got %d", rec.Code)
	}
	// An active session that roams onto the blocked IP MUST get 403 Forbidden and be terminated.
	if rec := pollSnapshot(cookieC, "203.0.113.10", "JP"); rec.Code != http.StatusForbidden {
		t.Fatalf("active session hitting API from blocked IP expected 403, got %d", rec.Code)
	}
	// Attempting /share?k=... from blocked IP returns 403.
	blockedEntry := httptest.NewRequest(http.MethodGet, "https://share.example.com/share?k="+url.QueryEscape(shareKey), nil)
	blockedEntry.Host = "share.example.com"
	blockedEntry.RemoteAddr = "172.17.0.2:44325"
	blockedEntry.Header.Set("X-Forwarded-Proto", "https")
	blockedEntry.Header.Set("CF-Connecting-IP", "203.0.113.10")
	blockedEntryRec := httptest.NewRecorder()
	h.ServeHTTP(blockedEntryRec, blockedEntry)
	if blockedEntryRec.Code != http.StatusForbidden {
		t.Fatalf("blocked IP entry expected 403, got %d", blockedEntryRec.Code)
	}

	// Single-use link protection: blocking IP before entry MUST NOT consume the once link.
	onceShare, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Single Use",
		Title:       "Once",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     WorkflowShareTTLOneTime,
	})
	if err != nil {
		wc.Close()
		t.Fatalf("create once share: %v", err)
	}
	if _, err := wc.RunWorkflowShareAction(context.Background(), onceShare.ID, ColabOneWorkflowShareActionRequest{
		Action: "block_ip",
		IP:     "203.0.113.55",
	}); err != nil {
		wc.Close()
		t.Fatalf("block_ip on once share: %v", err)
	}
	onceKey := extractShareKeyFromURL(t, onceShare.URL)
	reqOnceBlocked := httptest.NewRequest(http.MethodGet, "https://share.example.com/share?k="+url.QueryEscape(onceKey), nil)
	reqOnceBlocked.Host = "share.example.com"
	reqOnceBlocked.RemoteAddr = "172.17.0.2:44326"
	reqOnceBlocked.Header.Set("X-Forwarded-Proto", "https")
	reqOnceBlocked.Header.Set("CF-Connecting-IP", "203.0.113.55")
	recOnceBlocked := httptest.NewRecorder()
	h.ServeHTTP(recOnceBlocked, reqOnceBlocked)
	if recOnceBlocked.Code != http.StatusForbidden {
		t.Fatalf("blocked IP on once share expected 403, got %d", recOnceBlocked.Code)
	}
	// Legitimate IP MUST still be able to consume the single-use link!
	reqOnceOK := httptest.NewRequest(http.MethodGet, "https://share.example.com/share?k="+url.QueryEscape(onceKey), nil)
	reqOnceOK.Host = "share.example.com"
	reqOnceOK.RemoteAddr = "172.17.0.2:44327"
	reqOnceOK.Header.Set("X-Forwarded-Proto", "https")
	reqOnceOK.Header.Set("CF-Connecting-IP", "198.51.100.77")
	recOnceOK := httptest.NewRecorder()
	h.ServeHTTP(recOnceOK, reqOnceOK)
	if recOnceOK.Code != http.StatusFound {
		t.Fatalf("single-use link was mistakenly burned by blocked IP! status=%d", recOnceOK.Code)
	}

	// Unblock 203.0.113.10 -> can re-enter share cleanly.
	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action: "unblock_ip",
		IP:     "203.0.113.10",
	}); err != nil {
		wc.Close()
		t.Fatalf("unblock_ip failed: %v", err)
	}
	_ = activateFromCF("203.0.113.10", "JP", "Mozilla/5.0 Chrome/126.0")

	// Verify audit logs exclude snapshot polls, include guest/admin/blocked actions, and cap at 500 entries.
	detail2, err := wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil {
		wc.Close()
		t.Fatalf("detail2 failed: %v", err)
	}
	var sawRun, sawBlocked, sawKick, sawBlock, sawUnblock bool
	for _, entry := range detail2.Logs {
		if strings.Contains(entry.Action, "snapshot") {
			t.Fatalf("audit logs MUST NOT contain snapshot polling: %+v", entry)
		}
		if entry.Outcome == "blocked" {
			sawBlocked = true
		}
		switch entry.Action {
		case "workflow.run":
			sawRun = true
		case "admin.kick_session":
			sawKick = true
		case "admin.block_ip":
			sawBlock = true
		case "admin.unblock_ip":
			sawUnblock = true
		}
	}
	if !sawRun || !sawBlocked || !sawKick || !sawBlock || !sawUnblock {
		t.Fatalf("missing expected audit entries: run=%v blocked=%v kick=%v block=%v unblock=%v", sawRun, sawBlocked, sawKick, sawBlock, sawUnblock)
	}

	// Push 520 extra entries and verify ring buffer caps at 500 and persists across reload!
	for i := 0; i < 520; i++ {
		wc.appendWorkflowShareAuditLog(share.ID, ColabOneWorkflowShareAuditEntry{
			Actor:    "guest",
			Category: "workflow",
			Action:   "test.event",
			Outcome:  "ok",
			Summary:  fmt.Sprintf("event-%03d", i),
		})
	}
	wc.Close()

	// Reload from disk.
	wc2 := newWC()
	defer wc2.Close()
	detailReloaded, err := wc2.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil {
		t.Fatalf("detail after reload failed: %v", err)
	}
	if len(detailReloaded.Logs) != maxWorkflowShareAuditEntriesPerShare {
		t.Fatalf("expected persisted logs capped at %d, got %d", maxWorkflowShareAuditEntriesPerShare, len(detailReloaded.Logs))
	}
	if detailReloaded.Logs[0].Summary != "event-519" {
		t.Fatalf("expected newest entry first (event-519), got %q", detailReloaded.Logs[0].Summary)
	}

	// Delete share -> logs must be purged from memory and persisted file.
	if _, err := wc2.DeleteWorkflowShare(share.ID); err != nil {
		t.Fatalf("delete share failed: %v", err)
	}
	rawLogs, err := os.ReadFile(filepath.Join(dir, WorkflowShareAuditLogsFilename))
	if err == nil && strings.Contains(string(rawLogs), share.ID) {
		t.Fatalf("deleted share ID %s still present in %s", share.ID, WorkflowShareAuditLogsFilename)
	}
}

func TestAdminDirectOutputShareFromWorkflowShareAndGuestDeleteProtection(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 8, 2, 12, 0, 0, 0, time.UTC))

	const outID = "11111111111111111111111111111111"
	var deleteCalls int

	mockSnap := fmt.Sprintf(`{
		"runtime":{"state":"ready"},
		"workflows":[{"id":"fashion-tryon-h3","name":"AI 模特换装棚拍"}],
		"comfy_outputs":[{
			"id":"%s",
			"filename":"shot_01.png",
			"extension":"png",
			"kind":"image",
			"mime":"image/png",
			"size":12345,
			"workflow_id":"fashion-tryon-h3",
			"workflow_name":"AI 模特换装棚拍",
			"created_at":1765000000,
			"elapsed":24.5,
			"task_id":"task-album-1",
			"output_seq":12,
			"engine":"minimax_h3",
			"engine_label":"MiniMax-H3",
			"hand_refiner":"colab_flux_fill",
			"gpu_name":"NVIDIA RTX PRO 6000"
		}]
	}`, outID)

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  dir,
		Vault:      vault,
		FrontendFS: sampleFrontendFS,
		AppVersion: "2.0.0",
		Now:        clock.Now,
		FetchSnapshot: func(ctx context.Context) (string, error) {
			return mockSnap, nil
		},
		CallBridge: func(ctx context.Context, action string, payload map[string]any) (string, error) {
			if action == "snapshot" {
				return mockSnap, nil
			}
			if action == "comfyui.output.delete" {
				deleteCalls++
				return `{"ok":true}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	}); err != nil {
		t.Fatalf("enable webconsole: %v", err)
	}
	h := wc.Handler()

	// Create workflow share & record ownership of guest-produced output outID.
	wfShare, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Brand Partner A",
		Title:       "Partner Studio",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     WorkflowShareTTL24h,
	})
	if err != nil {
		t.Fatalf("create workflow share: %v", err)
	}
	wc.mu.Lock()
	wc.shareOutputOwners[outID] = colabOneShareOutputOwner{
		ShareID:      wfShare.ID,
		CreatedAt:    1765000000,
		Filename:     "shot_01.png",
		Extension:    "png",
		Kind:         "image",
		Mime:         "image/png",
		Size:         12345,
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		TaskID:       "task-album-1",
	}
	wc.mu.Unlock()

	wfKey := extractShareKeyFromURL(t, wfShare.URL)
	guestCookie := activateShareCookie(t, h, "127.0.0.1:3232", wfKey)

	// Admin creates an output share (/gallery) directly from this guest work under admin's own output-shares.json!
	outShare, err := wc.CreateOutputShare(ColabOneOutputShareCreateRequest{
		Title: "Admin Curated Lookbook",
		Groups: []ColabOneOutputShareGroupInput{
			{
				Title:     "Album 1",
				OutputIDs: []string{outID},
			},
		},
		TTLMode:                  OutputShareTTL7d,
		AllowDownload:            true,
		SourceWorkflowShareID:    wfShare.ID,
		SourceWorkflowShareLabel: wfShare.Label,
	})
	if err != nil {
		t.Fatalf("admin CreateOutputShare failed: %v", err)
	}
	if outShare.SourceWorkflowShareID != wfShare.ID || outShare.SourceWorkflowShareLabel != "Brand Partner A" {
		t.Fatalf("expected host-only source workflow share attribution, got %+v", outShare)
	}

	// 1. Host OutputSharesState includes source attribution, while public /api/gallery/manifest MUST NOT leak it!
	galKey := extractOutputShareKeyFromURL(t, outShare.URL)
	galCookie := activateOutputShareCookie(t, h, "127.0.0.1:3232", galKey)
	manReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/gallery/manifest", nil)
	manReq.Host = "127.0.0.1:3232"
	manReq.RemoteAddr = "127.0.0.1:54321"
	manReq.Header.Set(ClientHeaderName, OutputShareClientHeaderValue)
	manReq.AddCookie(galCookie)
	manRec := httptest.NewRecorder()
	h.ServeHTTP(manRec, manReq)
	if manRec.Code != http.StatusOK {
		t.Fatalf("gallery manifest failed: %d %s", manRec.Code, manRec.Body.String())
	}
	manBody := manRec.Body.String()
	for _, forbidden := range []string{"source_workflow_share", "Brand Partner A", wfShare.ID, "output_seq", "run_config", "hand_refiner"} {
		if strings.Contains(manBody, forbidden) {
			t.Fatalf("external /gallery manifest leaked host/technical field %q: %s", forbidden, manBody)
		}
	}

	// 2. Workflow Share Detail shows SharedByAdmin=true + AdminShareCount=1 AND admin.share_output audit log.
	detail, err := wc.GetWorkflowShareDetail(context.Background(), wfShare.ID)
	if err != nil {
		t.Fatalf("WorkflowShareDetail failed: %v", err)
	}
	if len(detail.Works) != 1 || !detail.Works[0].SharedByAdmin || detail.Works[0].AdminShareCount != 1 {
		t.Fatalf("expected work marked SharedByAdmin=true count=1, got %+v", detail.Works)
	}
	if detail.Works[0].OutputSeq != 12 || detail.Works[0].Engine != "minimax_h3" || detail.Works[0].HandRefiner != "colab_flux_fill" {
		t.Fatalf("expected provenance fields forwarded on Share Detail works, got %+v", detail.Works[0])
	}
	sawAdminShareLog := false
	for _, entry := range detail.Logs {
		if entry.Action == "admin.share_output" && entry.OutputID == outID {
			sawAdminShareLog = true
		}
	}
	if !sawAdminShareLog {
		t.Fatalf("expected admin.share_output audit log on workflow share, got %+v", detail.Logs)
	}

	// 3. Guest snapshot stamps protected_by_admin_share=true AND guest delete is blocked with 403!
	snapReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/share/snapshot", nil)
	snapReq.Host = "127.0.0.1:3232"
	snapReq.RemoteAddr = "127.0.0.1:54321"
	snapReq.Header.Set(ClientHeaderName, WorkflowShareClientHeaderValue)
	snapReq.AddCookie(guestCookie)
	snapRec := httptest.NewRecorder()
	h.ServeHTTP(snapRec, snapReq)
	if snapRec.Code != http.StatusOK || !strings.Contains(snapRec.Body.String(), `"protected_by_admin_share":true`) {
		t.Fatalf("expected protected_by_admin_share=true in guest snapshot, status=%d body=%s", snapRec.Code, snapRec.Body.String())
	}

	delRec := doShareCommand(t, h, "127.0.0.1:3232", guestCookie, "comfyui.output.delete", map[string]any{"id": outID}, nil)
	if delRec.Code != http.StatusForbidden {
		t.Fatalf("expected guest delete of admin-shared output blocked with 403, got %d body=%s", delRec.Code, delRec.Body.String())
	}
	if deleteCalls != 0 {
		t.Fatalf("bridge delete MUST NOT be invoked when protected by admin share, got %d calls", deleteCalls)
	}

	// 3b. LookupSharedTaskOrOutput resolves share origin by outputID or taskID while output exists.
	if sid, lbl, ok := wc.LookupSharedTaskOrOutput("", []string{outID}); !ok || sid != wfShare.ID || lbl != "Brand Partner A" {
		t.Fatalf("LookupSharedTaskOrOutput by outputID failed: sid=%q lbl=%q ok=%v", sid, lbl, ok)
	}
	if sid, lbl, ok := wc.LookupSharedTaskOrOutput("task-album-1", nil); !ok || sid != wfShare.ID || lbl != "Brand Partner A" {
		t.Fatalf("LookupSharedTaskOrOutput by taskID failed: sid=%q lbl=%q ok=%v", sid, lbl, ok)
	}
	if _, _, ok := wc.LookupSharedTaskOrOutput("unrelated-task", []string{"unrelated-out"}); ok {
		t.Fatal("LookupSharedTaskOrOutput should return false for non-shared items")
	}

	// 4. Once admin revokes the output share, guest deletion is allowed again!
	if _, err := wc.RevokeOutputShare(outShare.ID); err != nil {
		t.Fatalf("revoke output share failed: %v", err)
	}
	delRecAfter := doShareCommand(t, h, "127.0.0.1:3232", guestCookie, "comfyui.output.delete", map[string]any{"id": outID}, nil)
	if delRecAfter.Code != http.StatusOK || deleteCalls != 1 {
		t.Fatalf("expected guest delete allowed after admin share revoked, status=%d deleteCalls=%d body=%s", delRecAfter.Code, deleteCalls, delRecAfter.Body.String())
	}
}

func TestGuestWorkflowPresetsAllowedWorkflowFilteringAndLastActionHydration(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 8, 3, 9, 0, 0, 0, time.UTC))

	mockSnap := `{"runtime":{"state":"ready"},"workflows":[{"id":"fashion-tryon-h3","name":"Fashion"}],"comfy_outputs":[]}`
	newWC := func() *ColabOneWebConsole {
		return NewColabOneWebConsole(ColabOneWebConsoleOptions{
			ConfigDir:  dir,
			Vault:      vault,
			FrontendFS: sampleFrontendFS,
			AppVersion: "2.0.0",
			Now:        clock.Now,
			FetchSnapshot: func(ctx context.Context) (string, error) {
				return mockSnap, nil
			},
			CallBridge: func(ctx context.Context, action string, payload map[string]any) (string, error) {
				if action == "workflow.presets.list" {
					// Simulate backend returning presets for BOTH an allowed workflow AND a disallowed workflow.
					return `{"ok":true,"presets":[{"id":"p1","name":"Allowed","workflow_id":"fashion-tryon-h3"},{"id":"p2","name":"Disallowed","workflow_id":"digital-human-longcat"}]}`, nil
				}
				return `{"ok":true}`, nil
			},
		})
	}

	wc := newWC()
	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	}); err != nil {
		wc.Close()
		t.Fatalf("enable webconsole: %v", err)
	}
	h := wc.Handler()

	wfShare, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Presets Scope Share",
		Title:       "Scoped Studio",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     WorkflowShareTTL24h,
	})
	if err != nil {
		wc.Close()
		t.Fatalf("create share: %v", err)
	}
	wfKey := extractShareKeyFromURL(t, wfShare.URL)
	guestCookie := activateShareCookie(t, h, "127.0.0.1:3232", wfKey)

	// 1. Listing presets for a disallowed workflow_id must return 403 Forbidden.
	forbidRec := doShareCommand(t, h, "127.0.0.1:3232", guestCookie, "workflow.presets.list", map[string]any{
		"workflow_id": "digital-human-longcat",
	}, nil)
	if forbidRec.Code != http.StatusForbidden {
		wc.Close()
		t.Fatalf("expected 403 for disallowed workflow_id in workflow.presets.list, got %d body=%s", forbidRec.Code, forbidRec.Body.String())
	}

	// 2. Listing all presets filters out disallowed workflow presets from response.
	okRec := doShareCommand(t, h, "127.0.0.1:3232", guestCookie, "workflow.presets.list", map[string]any{}, nil)
	if okRec.Code != http.StatusOK {
		wc.Close()
		t.Fatalf("expected 200 for workflow.presets.list, got %d body=%s", okRec.Code, okRec.Body.String())
	}
	if !strings.Contains(okRec.Body.String(), `"Allowed"`) || strings.Contains(okRec.Body.String(), `"Disallowed"`) {
		wc.Close()
		t.Fatalf("expected disallowed preset filtered out, got %s", okRec.Body.String())
	}

	// 3. Reload from disk: session.LastAction is hydrated from persisted audit logs!
	wc.Close()
	wc2 := newWC()
	defer wc2.Close()
	detail, err := wc2.GetWorkflowShareDetail(context.Background(), wfShare.ID)
	if err != nil {
		t.Fatalf("GetWorkflowShareDetail after reload failed: %v", err)
	}
	if len(detail.Sessions) != 1 || detail.Sessions[0].LastAction == "" {
		t.Fatalf("expected hydrated LastAction on persisted session after reload, got %+v", detail.Sessions)
	}

	// 4. Third-party hand refinement replacement transfers share ownership from superseded source O1 to O2
	// even without active shareTasks and prunes O1 from shareOutputOwners!
	const origOutID = "22222222222222222222222222222222"
	const refinedOutID = "33333333333333333333333333333333"
	wc2.mu.Lock()
	wc2.shareOutputOwners[origOutID] = colabOneShareOutputOwner{
		ShareID:    wfShare.ID,
		ShareLabel: "Presets Scope Share",
		CreatedAt:  1765002000,
		TaskID:     "expired-task-99",
		Filename:   "01_orig.png",
	}
	wc2.mu.Unlock()

	snapWithReplacement := map[string]any{
		"runtime": map[string]any{"state": "ready"},
		"comfy_outputs": []any{
			map[string]any{
				"id":                     refinedOutID,
				"filename":               "01_orig_手部精修.png",
				"workflow_id":            "fashion-tryon-h3",
				"task_id":                "expired-task-99",
				"created_at":             float64(1765002000),
				"refined_from_output_id": origOutID,
				"replaces_source_output": true,
			},
		},
	}
	wc2.reconcileShareOutputsMap(snapWithReplacement, true)
	wc2.mu.RLock()
	_, origStillOwned := wc2.shareOutputOwners[origOutID]
	refinedOwner, refinedOwned := wc2.shareOutputOwners[refinedOutID]
	wc2.mu.RUnlock()
	if origStillOwned {
		t.Fatalf("expected superseded source %s pruned from shareOutputOwners", origOutID)
	}
	if !refinedOwned || refinedOwner.ShareID != wfShare.ID {
		t.Fatalf("expected refined output %s to inherit share ownership %s, got owned=%v owner=%+v", refinedOutID, wfShare.ID, refinedOwned, refinedOwner)
	}
}

func TestWorkflowShareRealTimePresenceStatesMultiTabActivityAndLeave(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 8, 1, 10, 0, 0, 0, time.UTC))

	var mu sync.Mutex
	var events []ColabOneWorkflowShareListState

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		Now:       clock.Now,
		OnWorkflowSharesChange: func(st ColabOneWorkflowShareListState) {
			mu.Lock()
			events = append(events, st)
			mu.Unlock()
		},
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			switch action {
			case "snapshot":
				return `{"runtime":{"state":"ready","gpu":{"name":"T4"}},"workflows":[{"id":"fashion-tryon-h3","name":"AI Try-On"}]}`, nil
			case "share.guest_config.summary":
				return `{"ok":true,"ai_providers":{},"model_count":0}`, nil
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

	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Live Presence Share",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	guestCookie := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, share.LocalURL))

	postPresence := func(body string, includeClientHeader bool) *httptest.ResponseRecorder {
		req := httptest.NewRequest(http.MethodPost, "http://"+host+"/api/share/presence", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		if includeClientHeader {
			req.Header.Set(ClientHeaderName, WorkflowShareClientHeaderValue)
		}
		if guestCookie != nil {
			req.AddCookie(guestCookie)
		}
		rec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rec, req)
		return rec
	}

	// Security: missing X-ColabOne-Client header rejected with 403; oversized body rejected with 413.
	if rec := postPresence(`{"tab_id":"tab_a","state":"active"}`, false); rec.Code != http.StatusForbidden {
		t.Fatalf("expected missing client header to return 403, got %d", rec.Code)
	}
	if rec := postPresence(`{"tab_id":"tab_a","state":"active","activity":"`+strings.Repeat("a", 3000)+`"}`, true); rec.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("expected oversized presence body to return 413, got %d", rec.Code)
	}

	mu.Lock()
	events = nil
	mu.Unlock()

	// 1. Tab A reports active viewing on workflow drawer -> online=1, bg=0, immediate event push!
	if rec := postPresence(`{"tab_id":"tab_a","state":"active","visible":true,"focused":true,"activity_kind":"workflow","workflow_id":"fashion-tryon-h3","activity":"AI Try-On"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence active expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	st := wc.WorkflowSharesState()
	if st.TotalOnlineSessions != 1 || st.TotalBackgroundSessions != 0 || st.PresenceVersion == 0 {
		t.Fatalf("expected 1 online / 0 background with presence_version>0, got %+v", st)
	}
	det, err := wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil || len(det.Sessions) != 1 {
		t.Fatalf("detail active failed: err=%v sessions=%+v", err, det.Sessions)
	}
	s0 := det.Sessions[0]
	if !s0.Online || s0.PresenceState != "active" || !s0.PageVisible || !s0.PageFocused || s0.CurrentActivityKind != "workflow" || s0.CurrentWorkflowID != "fashion-tryon-h3" || s0.TabCount != 1 {
		t.Fatalf("unexpected active session view: %+v", s0)
	}

	// 2. Tab A blurs (idle/unfocused) -> still counts as visible online=1, PresenceState=idle.
	if rec := postPresence(`{"tab_id":"tab_a","state":"idle","visible":true,"focused":false,"activity_kind":"workflow","workflow_id":"fashion-tryon-h3"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence idle expected 200, got %d", rec.Code)
	}
	det, _ = wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if !det.Sessions[0].Online || det.Sessions[0].PresenceState != "idle" || det.Sessions[0].PageFocused {
		t.Fatalf("expected idle unfocused session, got %+v", det.Sessions[0])
	}

	// 3. Tab A switches to background (hidden tab) -> IMMEDIATELY moves to online=0, background=1!
	if rec := postPresence(`{"tab_id":"tab_a","state":"background","visible":false,"focused":false,"activity_kind":"workflow","workflow_id":"fashion-tryon-h3"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence background expected 200, got %d", rec.Code)
	}
	st = wc.WorkflowSharesState()
	if st.TotalOnlineSessions != 0 || st.TotalBackgroundSessions != 1 {
		t.Fatalf("expected 0 online / 1 background after hiding tab, got %+v", st)
	}
	det, _ = wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if det.Sessions[0].Online || det.Sessions[0].PresenceState != "background" || det.Share.BackgroundSessions != 1 {
		t.Fatalf("expected background session in detail, got share=%+v sess=%+v", det.Share, det.Sessions[0])
	}

	// 4. Same visitor opens Tab B in foreground viewing outputs -> upgrades to active, TabCount=2!
	if rec := postPresence(`{"tab_id":"tab_b","state":"active","visible":true,"focused":true,"activity_kind":"outputs"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_b active expected 200, got %d", rec.Code)
	}
	st = wc.WorkflowSharesState()
	if st.TotalOnlineSessions != 1 || st.TotalBackgroundSessions != 0 {
		t.Fatalf("expected 1 online / 0 background with active tab_b, got %+v", st)
	}
	det, _ = wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if det.Sessions[0].PresenceState != "active" || det.Sessions[0].CurrentActivityKind != "outputs" || det.Sessions[0].TabCount != 2 {
		t.Fatalf("expected multi-tab active outputs view, got %+v", det.Sessions[0])
	}

	// 5. Closing Tab B (offline beacon) immediately drops back to Tab A's background state!
	if rec := postPresence(`{"tab_id":"tab_b","state":"offline"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_b offline expected 200, got %d", rec.Code)
	}
	st = wc.WorkflowSharesState()
	if st.TotalOnlineSessions != 0 || st.TotalBackgroundSessions != 1 {
		t.Fatalf("expected fallback to tab_a background after tab_b closes, got %+v", st)
	}

	// 6. Closing Tab A (offline beacon) immediately drops to offline (0ms lag)!
	if rec := postPresence(`{"tab_id":"tab_a","state":"offline"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_a offline expected 200, got %d", rec.Code)
	}
	st = wc.WorkflowSharesState()
	if st.TotalOnlineSessions != 0 || st.TotalBackgroundSessions != 0 {
		t.Fatalf("expected immediate 0 online / 0 background after last tab closes, got %+v", st)
	}
	det, _ = wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if det.Sessions[0].Online || det.Sessions[0].PresenceState != "offline" || det.Sessions[0].TabCount != 0 {
		t.Fatalf("expected immediate offline state, got %+v", det.Sessions[0])
	}

	// 7. Timeout verification: active tab expires after 8s; background tab stays alive at 15s and expires after 25s.
	if rec := postPresence(`{"tab_id":"tab_c","state":"active","visible":true,"focused":true,"activity_kind":"home"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_c active failed: %d", rec.Code)
	}
	clock.Advance(9 * time.Second)
	wc.maybeEmitSharePresenceChange()
	if st := wc.WorkflowSharesState(); st.TotalOnlineSessions != 0 {
		t.Fatalf("expected active tab_c expired after 9s, got %+v", st)
	}

	if rec := postPresence(`{"tab_id":"tab_d","state":"background","visible":false,"focused":false,"activity_kind":"home"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_d background failed: %d", rec.Code)
	}
	clock.Advance(15 * time.Second)
	if st := wc.WorkflowSharesState(); st.TotalBackgroundSessions != 1 {
		t.Fatalf("expected background tab_d still alive at 15s, got %+v", st)
	}
	clock.Advance(12 * time.Second)
	wc.maybeEmitSharePresenceChange()
	if st := wc.WorkflowSharesState(); st.TotalBackgroundSessions != 0 {
		t.Fatalf("expected background tab_d expired at 27s, got %+v", st)
	}

	// 8. Equal-priority multi-tab heartbeats must stay pinned to the most recently active/changed tab
	//    without ping-ponging activity or churning PresenceVersion on passive heartbeats.
	if rec := postPresence(`{"tab_id":"tab_x","state":"background","visible":false,"focused":false,"activity_kind":"workflow","workflow_id":"wf-a","activity":"Workflow A"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_x failed: %d", rec.Code)
	}
	clock.Advance(1 * time.Second)
	if rec := postPresence(`{"tab_id":"tab_y","state":"background","visible":false,"focused":false,"activity_kind":"outputs"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("presence tab_y failed: %d", rec.Code)
	}
	vStable := wc.WorkflowSharesState().PresenceVersion
	clock.Advance(2 * time.Second)
	// Passive heartbeat on older tab_x must NOT hijack primary activity from tab_y or bump PresenceVersion.
	if rec := postPresence(`{"tab_id":"tab_x","state":"background","visible":false,"focused":false,"activity_kind":"workflow","workflow_id":"wf-a","activity":"Workflow A"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("passive heartbeat tab_x failed: %d", rec.Code)
	}
	if st := wc.WorkflowSharesState(); st.PresenceVersion != vStable {
		t.Fatalf("passive multi-tab heartbeat must not churn PresenceVersion: want %d got %d", vStable, st.PresenceVersion)
	}
	det, _ = wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if det.Sessions[0].CurrentActivityKind != "outputs" || det.Sessions[0].TabCount != 2 {
		t.Fatalf("expected primary activity pinned to tab_y (outputs), got %+v", det.Sessions[0])
	}

	// 9. Non-presence emitWorkflowSharesChange (e.g. share update) must NOT swallow a pending presence change.
	wc.emitWorkflowSharesChange(wc.WorkflowSharesState())
	if rec := postPresence(`{"tab_id":"tab_x","state":"offline"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("tab_x offline failed: %d", rec.Code)
	}
	if rec := postPresence(`{"tab_id":"tab_y","state":"offline"}`, true); rec.Code != http.StatusOK {
		t.Fatalf("tab_y offline failed: %d", rec.Code)
	}
	if st := wc.WorkflowSharesState(); st.PresenceVersion <= vStable || st.TotalBackgroundSessions != 0 {
		t.Fatalf("expected offline transition to increment PresenceVersion and clear background count, got %+v", st)
	}

	mu.Lock()
	pushedCount := len(events)
	mu.Unlock()
	if pushedCount < 5 {
		t.Fatalf("expected live presence push callbacks on transitions, got %d", pushedCount)
	}
}

func TestWorkflowShareReuseOnlyExposesRuntimeStartOperation(t *testing.T) {
	currentSnap := `{"runtime":{"state":"stopped"},"operation":{"running":true,"kind":"runtime_start","title":"正在分配 G4 GPU","cancellable":true},"workflows":[],"comfy_outputs":[]}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) {
			return currentSnap, nil
		},
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			if action == "snapshot" {
				return currentSnap, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(true), BindMode: strPtr("loopback"), Port: intPtr(reserveFreePort(t))}); err != nil {
		t.Fatalf("enable console: %v", err)
	}
	host := strings.TrimPrefix(wc.State().LocalURL, "http://")
	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:         "Reuse-Only Share",
		WorkflowIDs:   []string{"fashion-tryon-h3"},
		TTLMode:       "24h",
		AllowGPUUse:   boolPtr(true),
		AllowGPUStart: boolPtr(false),
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	cookie := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, share.LocalURL))

	fetchGuestSnap := func() map[string]any {
		req := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
		req.AddCookie(cookie)
		rec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("guest snapshot expected 200, got %d: %s", rec.Code, rec.Body.String())
		}
		var out map[string]any
		if err := json.Unmarshal(rec.Body.Bytes(), &out); err != nil {
			t.Fatalf("decode guest snapshot: %v", err)
		}
		return out
	}

	// 1. Host runtime_start is exposed to reuse-only guests as non-cancellable so mobile shows the spinner banner.
	snap1 := fetchGuestSnap()
	op1 := shareAsMap(shareAsMap(snap1["runtime"])["operation"])
	if op1 == nil || !shareAsBool(op1["active"]) || shareAsBool(op1["cancellable"]) || shareAsString(op1["title"]) != "正在分配 G4 GPU" {
		t.Fatalf("expected active non-cancellable runtime_start operation for reuse-only share, got %+v", op1)
	}

	// 2. Host drive_connect must NOT be exposed to reuse-only guests.
	currentSnap = `{"runtime":{"state":"stopped"},"operation":{"running":true,"kind":"drive_connect","title":"挂载云盘","cancellable":true},"workflows":[],"comfy_outputs":[]}`
	snap2 := fetchGuestSnap()
	if op2 := shareAsMap(shareAsMap(snap2["runtime"])["operation"]); op2 != nil {
		t.Fatalf("drive_connect operation must not leak to reuse-only guest, got %+v", op2)
	}
}

func TestResolveClientIPBindModeLANAndTrustedProxies(t *testing.T) {
	wcLAN := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
	})
	defer wcLAN.Close()
	wcLAN.mu.Lock()
	wcLAN.cfg.BindMode = BindModeLAN
	wcLAN.cfg.PublicOrigin = "https://share.example.com"
	wcLAN.mu.Unlock()

	// Untrusted LAN/Docker peers MUST be ignored in BindModeLAN even with matching Host & PublicOrigin.
	for _, peer := range []string{"192.168.1.10:50000", "172.17.0.2:50000", "10.0.0.5:50000", "100.64.10.2:50000"} {
		req := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
		req.Host = "share.example.com"
		req.RemoteAddr = peer
		req.Header.Set("CF-Connecting-IP", "203.0.113.42")
		info := wcLAN.resolveClientIPInfo(req)
		if info.Source != "remote-addr" || info.ViaProxy {
			t.Fatalf("BindModeLAN untrusted peer %s must ignore forwarded headers, got %+v", peer, info)
		}
	}

	// Loopback peer in BindModeLAN with matching Host IS trusted; mismatched Host is ignored.
	reqLoopOK := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
	reqLoopOK.Host = "share.example.com:443"
	reqLoopOK.RemoteAddr = "127.0.0.1:41234"
	reqLoopOK.Header.Set("CF-Connecting-IP", "203.0.113.42")
	if info := wcLAN.resolveClientIPInfo(reqLoopOK); info.IP != "203.0.113.42" || info.Source != "cf-connecting-ip" {
		t.Fatalf("BindModeLAN loopback with matching Host expected CF IP, got %+v", info)
	}

	reqLoopBadHost := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/share", nil)
	reqLoopBadHost.Host = "127.0.0.1:3232"
	reqLoopBadHost.RemoteAddr = "127.0.0.1:41234"
	reqLoopBadHost.Header.Set("CF-Connecting-IP", "203.0.113.42")
	if info := wcLAN.resolveClientIPInfo(reqLoopBadHost); info.IP != "127.0.0.1" || info.Source != "remote-addr" {
		t.Fatalf("mismatched Host must ignore CF-Connecting-IP, got %+v", info)
	}

	// Explicit TrustedProxies allowlist permits a configured Docker/LAN proxy in BindModeLAN.
	wcTrusted := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:      t.TempDir(),
		Vault:          newMemoryVault(),
		TrustedProxies: []netip.Prefix{netip.MustParsePrefix("172.17.0.0/16")},
	})
	defer wcTrusted.Close()
	wcTrusted.mu.Lock()
	wcTrusted.cfg.BindMode = BindModeLAN
	wcTrusted.cfg.PublicOrigin = "https://share.example.com"
	wcTrusted.mu.Unlock()

	reqDocker := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
	reqDocker.Host = "share.example.com"
	reqDocker.RemoteAddr = "172.17.0.2:50000"
	reqDocker.Header.Set("CF-Connecting-IP", "203.0.113.99")
	if info := wcTrusted.resolveClientIPInfo(reqDocker); info.IP != "203.0.113.99" || info.Source != "cf-connecting-ip" {
		t.Fatalf("explicitly trusted Docker proxy expected CF IP, got %+v", info)
	}
	reqOtherLAN := httptest.NewRequest(http.MethodGet, "https://share.example.com/share", nil)
	reqOtherLAN.Host = "share.example.com"
	reqOtherLAN.RemoteAddr = "192.168.1.10:50000"
	reqOtherLAN.Header.Set("CF-Connecting-IP", "203.0.113.99")
	if info := wcTrusted.resolveClientIPInfo(reqOtherLAN); info.IP != "192.168.1.10" || info.Source != "remote-addr" {
		t.Fatalf("non-allowlisted LAN peer must still be ignored, got %+v", info)
	}
}
