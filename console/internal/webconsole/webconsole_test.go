package webconsole

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"testing"
	"testing/fstest"
	"time"

	"github.com/coder/websocket"
	"github.com/luolongfei/ColabOne/console/internal/brandicon"
)

type memoryVault struct {
	mu   sync.Mutex
	data map[string][]byte
}

func newMemoryVault() *memoryVault {
	return &memoryVault{data: make(map[string][]byte)}
}

func (m *memoryVault) GetJSON(name string, dest any) (bool, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	raw, ok := m.data[name]
	if !ok {
		return false, nil
	}
	if err := json.Unmarshal(raw, dest); err != nil {
		return false, err
	}
	return true, nil
}

func (m *memoryVault) Set(name string, value any) error {
	raw, err := json.Marshal(value)
	if err != nil {
		return err
	}
	m.mu.Lock()
	m.data[name] = raw
	m.mu.Unlock()
	return nil
}

func (m *memoryVault) Delete(name string) error {
	m.mu.Lock()
	delete(m.data, name)
	m.mu.Unlock()
	return nil
}

type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func newFakeClock(t time.Time) *fakeClock {
	return &fakeClock{now: t}
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	c.now = c.now.Add(d)
	c.mu.Unlock()
}

func isLoopbackListenAddr(address string) bool {
	host, _, err := net.SplitHostPort(address)
	if err != nil || host == "" {
		return false
	}
	if strings.EqualFold(host, "localhost") {
		return true
	}
	addr, err := netip.ParseAddr(host)
	return err == nil && addr.IsLoopback()
}

// TestMain enforces that unit tests never accidentally bind non-loopback
// network interfaces (such as ":<port>" or "0.0.0.0:<port>"), which would
// expose ephemeral test listeners on the host network and trigger Windows/macOS
// firewall prompts. Tests covering BindModeLAN must inject wc.listenFn.
func TestMain(m *testing.M) {
	origListen := defaultNetListen
	defaultNetListen = func(network, address string) (net.Listener, error) {
		if !isLoopbackListenAddr(address) {
			return nil, fmt.Errorf("unit test attempted non-loopback bind %s %q; inject wc.listenFn instead", network, address)
		}
		return origListen(network, address)
	}
	code := m.Run()
	defaultNetListen = origListen
	os.Exit(code)
}

type recordedListenCall struct {
	network string
	address string
}

// newLoopbackRedirectListenFn records every requested (network, address) bind
// while redirecting non-loopback binds onto a real IPv4 loopback socket on the
// same port. This keeps real socket lifecycle and port-conflict semantics
// intact without exposing host network interfaces or triggering OS firewalls.
func newLoopbackRedirectListenFn() (func(network, address string) (net.Listener, error), func() []recordedListenCall) {
	var mu sync.Mutex
	var calls []recordedListenCall
	fn := func(network, address string) (net.Listener, error) {
		mu.Lock()
		calls = append(calls, recordedListenCall{network: network, address: address})
		mu.Unlock()
		if isLoopbackListenAddr(address) {
			return net.Listen(network, address)
		}
		_, port, err := net.SplitHostPort(address)
		if err != nil {
			return nil, err
		}
		return net.Listen("tcp4", net.JoinHostPort("127.0.0.1", port))
	}
	snapshot := func() []recordedListenCall {
		mu.Lock()
		defer mu.Unlock()
		out := make([]recordedListenCall, len(calls))
		copy(out, calls)
		return out
	}
	return fn, snapshot
}

func assertRecordedListenCall(t *testing.T, calls []recordedListenCall, wantNetwork, wantAddress string) {
	t.Helper()
	for _, call := range calls {
		if call.network == wantNetwork && call.address == wantAddress {
			return
		}
	}
	t.Fatalf("expected listen call (%q, %q), got %+v", wantNetwork, wantAddress, calls)
}

func reserveFreePort(t *testing.T) int {
	t.Helper()
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("reserve free port: %v", err)
	}
	port := ln.Addr().(*net.TCPAddr).Port
	_ = ln.Close()
	return port
}

func boolPtr(v bool) *bool    { return &v }
func intPtr(v int) *int       { return &v }
func strPtr(v string) *string { return &v }

func sampleFrontendFS() fs.FS {
	return fstest.MapFS{
		"index.html":        &fstest.MapFile{Data: []byte("<!doctype html><html><body>ColabOne App</body></html>")},
		"assets/app.js":     &fstest.MapFile{Data: []byte("console.log('colabone');")},
		"assets/font.woff2": &fstest.MapFile{Data: []byte("wOF2fakefontdata")},
		".env":              &fstest.MapFile{Data: []byte("SECRET=1")},
		"assets/.hidden":    &fstest.MapFile{Data: []byte("hidden")},
	}
}

func loginForCookie(t *testing.T, h http.Handler, host, passcode string, extraHeaders map[string]string) *http.Cookie {
	t.Helper()
	body, _ := json.Marshal(map[string]string{"passcode": passcode})
	req := httptest.NewRequest(http.MethodPost, "http://"+host+"/_colabone_web/login", bytes.NewReader(body))
	req.Host = host
	req.RemoteAddr = "127.0.0.1:54321"
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set(ClientHeaderName, ClientHeaderValue)
	for k, v := range extraHeaders {
		req.Header.Set(k, v)
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("login expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	for _, c := range rec.Result().Cookies() {
		if c.Name == SessionCookieName {
			return c
		}
	}
	t.Fatalf("expected %s cookie in login response", SessionCookieName)
	return nil
}

func TestConfigDefaultsPersistenceAndReload(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  dir,
		Vault:      vault,
		AppVersion: "1.2.3",
	})
	listenFn, recorded := newLoopbackRedirectListenFn()
	wc.listenFn = listenFn
	defer wc.Close()

	st := wc.State()
	if st.Enabled || st.Running {
		t.Fatalf("expected disabled/stopped by default, got %+v", st)
	}
	if st.BindMode != BindModeLoopback || st.Port != DefaultPort || st.PublicOrigin != "" {
		t.Fatalf("unexpected default config: %+v", st)
	}
	if st.LocalURL != fmt.Sprintf("http://127.0.0.1:%d", DefaultPort) {
		t.Fatalf("unexpected LocalURL: %q", st.LocalURL)
	}
	if st.HasPasscode || st.PasscodePreview != "" {
		t.Fatalf("expected no passcode initially, got HasPasscode=%v preview=%q", st.HasPasscode, st.PasscodePreview)
	}

	port := reserveFreePort(t)
	st, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:      boolPtr(true),
		BindMode:     strPtr(BindModeLAN),
		Port:         intPtr(port),
		PublicOrigin: strPtr("Console.Example.COM/"),
	})
	if err != nil {
		t.Fatalf("Update failed: %v", err)
	}
	if !st.Enabled || !st.Running || st.BindMode != BindModeLAN || st.Port != port {
		t.Fatalf("unexpected running state: %+v", st)
	}
	assertRecordedListenCall(t, recorded(), "tcp", fmt.Sprintf(":%d", port))
	if st.PublicOrigin != "https://console.example.com" {
		t.Fatalf("expected normalized PublicOrigin, got %q", st.PublicOrigin)
	}
	if !st.HasPasscode || !strings.Contains(st.PasscodePreview, "••••") {
		t.Fatalf("expected auto-generated masked passcode, got %+v", st)
	}
	wc.Close()

	// Verify persisted web-console.json reloads cleanly on a new instance.
	wc2 := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
	})
	listenFn2, recorded2 := newLoopbackRedirectListenFn()
	wc2.listenFn = listenFn2
	defer wc2.Close()

	st2 := wc2.State()
	if !st2.Enabled || st2.Running {
		t.Fatalf("constructor must load Enabled=true without auto-starting, got %+v", st2)
	}
	if st2.BindMode != BindModeLAN || st2.Port != port || st2.PublicOrigin != "https://console.example.com" {
		t.Fatalf("reloaded config mismatch: %+v", st2)
	}
	if !st2.HasPasscode {
		t.Fatalf("expected persisted passcode detected on reload")
	}

	if err := wc2.StartIfEnabled(); err != nil {
		t.Fatalf("StartIfEnabled failed: %v", err)
	}
	if !wc2.State().Running {
		t.Fatalf("expected running after StartIfEnabled")
	}
	assertRecordedListenCall(t, recorded2(), "tcp", fmt.Sprintf(":%d", port))
}

func TestCorruptConfigFallsBackToDefaults(t *testing.T) {
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, ConfigFilename), []byte("{invalid json"), 0o644); err != nil {
		t.Fatal(err)
	}
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{ConfigDir: dir})
	defer wc.Close()
	st := wc.State()
	if st.Enabled || st.BindMode != BindModeLoopback || st.Port != DefaultPort || st.PublicOrigin != "" {
		t.Fatalf("expected default fallback on corrupt JSON, got %+v", st)
	}
}

func TestStartIfEnabledOccupiedPortRecordsLastError(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()

	blocker, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer blocker.Close()
	occupiedPort := blocker.Addr().(*net.TCPAddr).Port

	cfgBytes, _ := json.Marshal(ColabOneWebConsoleConfig{
		Enabled:  true,
		BindMode: BindModeLoopback,
		Port:     occupiedPort,
	})
	if err := os.WriteFile(filepath.Join(dir, ConfigFilename), cfgBytes, 0o644); err != nil {
		t.Fatal(err)
	}

	var stateChanges []ColabOneWebConsoleState
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		OnStateChange: func(s ColabOneWebConsoleState) {
			stateChanges = append(stateChanges, s)
		},
	})
	defer wc.Close()

	err = wc.StartIfEnabled()
	if err == nil {
		t.Fatalf("expected StartIfEnabled to fail on occupied port")
	}
	if !strings.Contains(err.Error(), "端口已被占用") {
		t.Fatalf("expected occupied-port Chinese error, got %q", err.Error())
	}
	st := wc.State()
	if st.Running || st.LastError == "" {
		t.Fatalf("expected Running=false and LastError populated, got %+v", st)
	}
	if len(stateChanges) == 0 {
		t.Fatalf("expected OnStateChange to fire on startup error")
	}
}

func TestUpdateValidationAndHotApply(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	var logs []string
	var mu sync.Mutex

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		OnLog: func(msg, src, level string) {
			mu.Lock()
			logs = append(logs, fmt.Sprintf("%s|%s|%s", src, level, msg))
			mu.Unlock()
		},
	})
	defer wc.Close()

	// Invalid bind_mode
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr("wan")}); err == nil {
		t.Fatalf("expected invalid bind_mode error")
	}
	// Invalid ports
	for _, badPort := range []int{0, 80, 1023, 65536, -1} {
		if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Port: intPtr(badPort)}); err == nil {
			t.Fatalf("expected invalid port %d to fail", badPort)
		}
	}
	// Invalid PublicOrigin values
	invalidOrigins := []string{
		"http://example.com",
		"ftp://example.com",
		"https://user:pass@example.com",
		"https://example.com:8443",
		"https://example.com/sub",
		"https://example.com?foo=bar",
		"https://example.com#frag",
		"https://localhost",
		"https://127.0.0.1",
		"https://[::1]",
		"https://box.local",
		"https://svc.internal",
		"not-a-domain",
		"https://example.com//",
	}
	for _, bad := range invalidOrigins {
		if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{PublicOrigin: strPtr(bad)}); err == nil {
			t.Fatalf("expected invalid PublicOrigin %q to be rejected", bad)
		}
	}
	// Valid PublicOrigin values (including trycloudflare.com)
	validCases := map[string]string{
		"Example.COM":                      "https://example.com",
		"https://Demo.TryCloudflare.com/":  "https://demo.trycloudflare.com",
		"https://sub.console.colabone.dev": "https://sub.console.colabone.dev",
		"":                                 "",
	}
	for in, want := range validCases {
		st, err := wc.Update(ColabOneWebConsoleUpdateRequest{PublicOrigin: strPtr(in)})
		if err != nil {
			t.Fatalf("PublicOrigin %q unexpectedly failed: %v", in, err)
		}
		if st.PublicOrigin != want {
			t.Fatalf("PublicOrigin %q normalized to %q, want %q", in, st.PublicOrigin, want)
		}
	}

	// Enabling on occupied port rolls back Enabled=false
	blocker, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer blocker.Close()
	occupiedPort := blocker.Addr().(*net.TCPAddr).Port

	st, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(occupiedPort),
	})
	if err == nil || !strings.Contains(err.Error(), "端口已被占用") {
		t.Fatalf("expected occupied-port error, got %v", err)
	}
	if st.Enabled || st.Running {
		t.Fatalf("expected rollback on occupied port, got %+v", st)
	}

	// Enable on free port1
	port1 := reserveFreePort(t)
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port1),
	})
	if err != nil {
		t.Fatalf("enable on port1 failed: %v", err)
	}
	if !st.Enabled || !st.Running || st.ListenAddr != fmt.Sprintf("127.0.0.1:%d", port1) {
		t.Fatalf("unexpected enabled state: %+v", st)
	}

	// Attempt to swap to occupied port -> old listener stays alive and healthy without poisoning LastError!
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{Port: intPtr(occupiedPort)})
	if err == nil {
		t.Fatalf("expected port swap to occupied port to fail")
	}
	if !st.Running || st.Port != port1 || st.LastError != "" {
		t.Fatalf("expected old listener on port1 to stay alive with empty LastError, got %+v", st)
	}

	// Update only PublicOrigin while running (in-place without dropping listener)
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{PublicOrigin: strPtr("https://console.example.com")})
	if err != nil {
		t.Fatalf("in-place PublicOrigin update failed: %v", err)
	}
	if !st.Running || st.Port != port1 || st.PublicOrigin != "https://console.example.com" {
		t.Fatalf("unexpected in-place update state: %+v", st)
	}

	// Swap to free port2 and LAN mode
	listenFn, recorded := newLoopbackRedirectListenFn()
	wc.listenFn = listenFn
	wc.listInterfaceIPs = func() []netip.Addr {
		return []netip.Addr{netip.MustParseAddr("192.168.1.42"), netip.MustParseAddr("10.0.0.5")}
	}
	port2 := reserveFreePort(t)
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{
		BindMode: strPtr(BindModeLAN),
		Port:     intPtr(port2),
	})
	if err != nil {
		t.Fatalf("swap to port2/LAN failed: %v", err)
	}
	if !st.Running || st.Port != port2 || st.ListenAddr != fmt.Sprintf("0.0.0.0:%d", port2) {
		t.Fatalf("unexpected swapped state: %+v", st)
	}
	assertRecordedListenCall(t, recorded(), "tcp", fmt.Sprintf(":%d", port2))
	if len(st.LanURLs) != 2 || st.LanURLs[0] != fmt.Sprintf("http://10.0.0.5:%d", port2) || st.LanURLs[1] != fmt.Sprintf("http://192.168.1.42:%d", port2) {
		t.Fatalf("unexpected LanURLs: %v", st.LanURLs)
	}

	// Disable clears sessions and stops listener
	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	_ = loginForCookie(t, wc.Handler(), fmt.Sprintf("127.0.0.1:%d", port2), passcode, nil)
	if wc.State().ActiveSessions != 1 {
		t.Fatalf("expected 1 active session")
	}
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(false)})
	if err != nil {
		t.Fatalf("disable failed: %v", err)
	}
	if st.Enabled || st.Running || st.ActiveSessions != 0 {
		t.Fatalf("expected stopped state with 0 sessions, got %+v", st)
	}

	mu.Lock()
	defer mu.Unlock()
	if len(logs) == 0 {
		t.Fatalf("expected activity logs under %q", webConsoleLogSource)
	}
	for _, entry := range logs {
		if !strings.HasPrefix(entry, webConsoleLogSource+"|") {
			t.Fatalf("unexpected log source: %q", entry)
		}
		if strings.Contains(entry, passcode) {
			t.Fatalf("passcode leaked in log entry: %q", entry)
		}
	}
}

func TestPasscodeGenerationValidationAndSessionRevocation(t *testing.T) {
	vault := newMemoryVault()
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     vault,
	})
	defer wc.Close()

	// Passcode() generates and persists even while disabled
	p1, err := wc.Passcode()
	if err != nil {
		t.Fatalf("Passcode() failed: %v", err)
	}
	if !strings.HasPrefix(p1, "co_web_") || len(p1) != len("co_web_")+32 {
		t.Fatalf("unexpected generated passcode format: %q (len=%d)", p1, len(p1))
	}
	st := wc.State()
	if !st.HasPasscode || st.PasscodePreview != p1[:4]+"••••"+p1[len(p1)-4:] {
		t.Fatalf("unexpected passcode preview: %+v", st)
	}

	// Invalid custom passcodes
	for _, bad := range []string{"short77", " leading123", "trailing123 ", "has\nnewline1", "has\x00nul123", strings.Repeat("a", 129)} {
		if _, err := wc.SetPasscode(bad); err == nil {
			t.Fatalf("expected invalid custom passcode %q to fail", bad)
		}
	}

	// Short valid 8-char passcode uses full masked preview
	st, err = wc.SetPasscode("12345678")
	if err != nil {
		t.Fatalf("SetPasscode 8-char failed: %v", err)
	}
	if st.PasscodePreview != "••••••••" {
		t.Fatalf("expected full mask for <10 rune passcode, got %q", st.PasscodePreview)
	}

	// Active session and ticket are revoked when passcode changes
	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(true), Port: intPtr(port)}); err != nil {
		t.Fatal(err)
	}
	cookie := loginForCookie(t, wc.Handler(), fmt.Sprintf("127.0.0.1:%d", port), "12345678", nil)
	ticket, err := wc.CreateLoginTicket(false)
	if err != nil {
		t.Fatal(err)
	}

	// Empty SetPasscode generates a fresh random passcode and revokes sessions/tickets
	st, err = wc.SetPasscode("   ")
	if err != nil {
		t.Fatalf("SetPasscode regenerate failed: %v", err)
	}
	if st.ActiveSessions != 0 {
		t.Fatalf("expected sessions revoked after SetPasscode, got %d", st.ActiveSessions)
	}
	p2, err := wc.Passcode()
	if err != nil || p2 == "12345678" || !strings.HasPrefix(p2, "co_web_") {
		t.Fatalf("expected new random passcode, got %q err=%v", p2, err)
	}

	// Old session cookie must now be rejected
	req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	req.AddCookie(cookie)
	rec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(rec, req)
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("expected revoked cookie to return 401, got %d", rec.Code)
	}

	// Old ticket must now be rejected
	u, _ := url.Parse(ticket.LocalURL)
	tReq := httptest.NewRequest(http.MethodGet, u.RequestURI(), nil)
	tReq.Host = u.Host
	tRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(tRec, tReq)
	if tRec.Code != http.StatusUnauthorized {
		t.Fatalf("expected revoked ticket to return 401, got %d", tRec.Code)
	}

	// RevokeSessions clears active sessions
	c2 := loginForCookie(t, wc.Handler(), fmt.Sprintf("127.0.0.1:%d", port), p2, nil)
	if wc.State().ActiveSessions != 1 {
		t.Fatalf("expected 1 active session before revoke")
	}
	st = wc.RevokeSessions()
	if st.ActiveSessions != 0 {
		t.Fatalf("expected 0 active sessions after RevokeSessions")
	}
	req2 := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	req2.AddCookie(c2)
	rec2 := httptest.NewRecorder()
	wc.Handler().ServeHTTP(rec2, req2)
	if rec2.Code != http.StatusUnauthorized {
		t.Fatalf("expected 401 after RevokeSessions, got %d", rec2.Code)
	}
}

func TestHostHeaderValidation(t *testing.T) {
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
	})
	defer wc.Close()
	wc.listInterfaceIPs = func() []netip.Addr {
		return []netip.Addr{netip.MustParseAddr("192.168.50.10")}
	}

	// Malformed Host rejected with 400
	for _, badHost := range []string{"", "bad host", "evil.com/path", "evil.com:99999", "[::1"} {
		req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		req.Host = badHost
		rec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rec, req)
		if rec.Code != http.StatusBadRequest {
			t.Fatalf("host %q expected 400, got %d", badHost, rec.Code)
		}
	}

	// When PublicOrigin is empty in loopback mode: ONLY loopback hosts are permitted (DNS rebinding protection).
	for _, h := range []string{"127.0.0.1:3232", "localhost:3232", "[::1]:3232"} {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		r.Host = h
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusOK {
			t.Fatalf("expected loopback host %q allowed when PublicOrigin empty, got %d", h, w.Code)
		}
	}
	for _, blocked := range []string{"random-tunnel.trycloudflare.com", "evil.example.com", "192.168.50.10:3232"} {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		r.Host = blocked
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusForbidden {
			t.Fatalf("expected non-loopback host %q blocked (403) in loopback mode when PublicOrigin empty, got %d", blocked, w.Code)
		}
	}

	// When PublicOrigin is empty in LAN mode: loopback + active local interface IPs allowed; arbitrary hostnames blocked.
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr(BindModeLAN)}); err != nil {
		t.Fatal(err)
	}
	for _, allowed := range []string{"127.0.0.1:3232", "localhost:3232", "[::1]:3232", "192.168.50.10:3232"} {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		r.Host = allowed
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusOK {
			t.Fatalf("expected host %q allowed in LAN mode with empty PublicOrigin, got %d", allowed, w.Code)
		}
	}
	for _, blocked := range []string{"random-tunnel.trycloudflare.com", "evil.example.com", "192.168.50.99:3232"} {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		r.Host = blocked
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusForbidden {
			t.Fatalf("expected host %q blocked (403) in LAN mode with empty PublicOrigin, got %d", blocked, w.Code)
		}
	}

	// When PublicOrigin is configured in loopback mode:
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		BindMode:     strPtr(BindModeLoopback),
		PublicOrigin: strPtr("https://console.example.com"),
	}); err != nil {
		t.Fatal(err)
	}

	allowedLoopback := []string{"127.0.0.1:3232", "localhost:3232", "[::1]:3232", "console.example.com", "CONSOLE.EXAMPLE.COM:443"}
	for _, h := range allowedLoopback {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		r.Host = h
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusOK {
			t.Fatalf("expected host %q allowed, got %d", h, w.Code)
		}
	}
	for _, blocked := range []string{"evil.example.com", "192.168.50.10:3232"} {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
		r.Host = blocked
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusForbidden {
			t.Fatalf("expected host %q blocked (403) in loopback mode, got %d", blocked, w.Code)
		}
	}

	// In LAN mode, local interface IP is also allowed while unknown hosts remain blocked
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr(BindModeLAN)}); err != nil {
		t.Fatal(err)
	}
	lanReq := httptest.NewRequest(http.MethodGet, "http://192.168.50.10:3232/_colabone_web/login", nil)
	lanReq.Host = "192.168.50.10:3232"
	lanRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(lanRec, lanReq)
	if lanRec.Code != http.StatusOK {
		t.Fatalf("expected LAN interface IP allowed in LAN mode, got %d", lanRec.Code)
	}
	otherReq := httptest.NewRequest(http.MethodGet, "http://192.168.50.99:3232/_colabone_web/login", nil)
	otherReq.Host = "192.168.50.99:3232"
	otherRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(otherRec, otherReq)
	if otherRec.Code != http.StatusForbidden {
		t.Fatalf("expected non-local IP rejected in LAN mode, got %d", otherRec.Code)
	}
}

func TestLoginPageRateLimitingCookiesTicketsAndLogout(t *testing.T) {
	clk := newFakeClock(time.Date(2026, 11, 25, 12, 0, 0, 0, time.UTC))
	vault := newMemoryVault()
	locale := "zh-CN"

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  t.TempDir(),
		Vault:      vault,
		Now:        clk.Now,
		GetLocale:  func() string { return locale },
		FrontendFS: sampleFrontendFS,
	})
	defer wc.Close()

	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:      boolPtr(true),
		Port:         intPtr(port),
		PublicOrigin: strPtr("https://console.example.com"),
	}); err != nil {
		t.Fatal(err)
	}
	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}

	// 1. Login page headers and localized content
	req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
	rec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("login page expected 200, got %d", rec.Code)
	}
	if rec.Header().Get("Content-Security-Policy") == "" ||
		rec.Header().Get("Cache-Control") != "no-store" ||
		rec.Header().Get("X-Frame-Options") != "DENY" ||
		rec.Header().Get("X-Content-Type-Options") != "nosniff" ||
		rec.Header().Get("Referrer-Policy") != "no-referrer" {
		t.Fatalf("missing required security headers on login page: %v", rec.Header())
	}
	if !strings.Contains(rec.Body.String(), "ColabOne") || !strings.Contains(rec.Body.String(), "X-ColabOne-Client") {
		t.Fatalf("login page missing expected brand/fetch client header")
	}

	locale = "en-US"
	enRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(enRec, httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil))
	if !strings.Contains(enRec.Body.String(), "Unlock ColabOne Console") {
		t.Fatalf("expected en-US localized login page")
	}

	// Verify Accept-Language precedence (zh-Hant-HK/zh-MO/yue -> zh-HK before zh-Hant -> zh-TW) and formal HK wording
	if got := localeFromAcceptLanguage("zh-Hant-HK,zh-TW;q=0.9,en;q=0.8"); got != "zh-HK" {
		t.Fatalf("expected zh-Hant-HK -> zh-HK, got %q", got)
	}
	if got := localeFromAcceptLanguage("zh-MO,en;q=0.8"); got != "zh-HK" {
		t.Fatalf("expected zh-MO -> zh-HK, got %q", got)
	}
	if got := localeFromAcceptLanguage("yue-Hant-HK,zh;q=0.8"); got != "zh-HK" {
		t.Fatalf("expected yue-Hant-HK -> zh-HK, got %q", got)
	}
	if got := localeFromAcceptLanguage("zh-Hant-TW,en;q=0.8"); got != "zh-TW" {
		t.Fatalf("expected zh-Hant-TW -> zh-TW, got %q", got)
	}
	hkCopy := colabOneWebLoginCopyByLocale["zh-HK"]
	if strings.Contains(hkCopy.description, "嘅") {
		t.Fatalf("zh-HK login copy must use formal written Chinese, got %q", hkCopy.description)
	}

	// Login POST without anti-CSRF client header must be rejected with 403
	noHeaderBody, _ := json.Marshal(map[string]string{"passcode": passcode})
	noHeaderReq := httptest.NewRequest(http.MethodPost, "http://127.0.0.1/_colabone_web/login", bytes.NewReader(noHeaderBody))
	noHeaderRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(noHeaderRec, noHeaderReq)
	if noHeaderRec.Code != http.StatusForbidden {
		t.Fatalf("login POST without %s expected 403, got %d", ClientHeaderName, noHeaderRec.Code)
	}

	// 2. Per-IP login rate limiter (5 failures in 5 min -> 429) with localized errors
	attempt := func(remoteAddr, cfIP, pw string) *httptest.ResponseRecorder {
		b, _ := json.Marshal(map[string]string{"passcode": pw})
		targetURL := "http://127.0.0.1/_colabone_web/login"
		if cfIP != "" {
			targetURL = "http://console.example.com/_colabone_web/login"
		}
		r := httptest.NewRequest(http.MethodPost, targetURL, bytes.NewReader(b))
		r.RemoteAddr = remoteAddr
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		if cfIP != "" {
			r.Header.Set("CF-Connecting-IP", cfIP)
		}
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}

	// Loopback remoteAddr honors CF-Connecting-IP and returns en-US error copy
	for i := 0; i < 5; i++ {
		w := attempt("127.0.0.1:1234", "203.0.113.10", "wrong-passcode")
		if w.Code != http.StatusUnauthorized {
			t.Fatalf("attempt %d expected 401, got %d", i+1, w.Code)
		}
		if !strings.Contains(w.Body.String(), "Incorrect access passcode") {
			t.Fatalf("expected en-US invalid passcode error, got %q", w.Body.String())
		}
	}
	blocked := attempt("127.0.0.1:1234", "203.0.113.10", passcode)
	if blocked.Code != http.StatusTooManyRequests || blocked.Header().Get("Retry-After") == "" {
		t.Fatalf("expected 429 with Retry-After after 5 failures, got %d header=%v", blocked.Code, blocked.Header())
	}
	if !strings.Contains(blocked.Body.String(), "Too many attempts") {
		t.Fatalf("expected en-US rate-limit error, got %q", blocked.Body.String())
	}

	// Different CF-Connecting-IP from loopback is NOT blocked
	otherCF := attempt("127.0.0.1:1234", "203.0.113.11", passcode)
	if otherCF.Code != http.StatusOK {
		t.Fatalf("different CF-Connecting-IP should succeed, got %d", otherCF.Code)
	}

	// Non-loopback remoteAddr ignores spoofed CF-Connecting-IP
	for i := 0; i < 5; i++ {
		w := attempt("198.51.100.7:4444", fmt.Sprintf("198.51.100.%d", i+20), "wrong")
		if w.Code != http.StatusUnauthorized {
			t.Fatalf("non-loopback attempt %d expected 401, got %d", i+1, w.Code)
		}
	}
	spoofed := attempt("198.51.100.7:4444", "198.51.100.99", passcode)
	if spoofed.Code != http.StatusTooManyRequests {
		t.Fatalf("expected spoofed CF-Connecting-IP on non-loopback to still be rate-limited, got %d", spoofed.Code)
	}

	// Advance past 5-minute window: rate limit resets and login succeeds with Secure cookie under HTTPS proxy
	clk.Advance(5*time.Minute + time.Second)
	httpsCookie := loginForCookie(t, wc.Handler(), "console.example.com", passcode, map[string]string{
		"X-Forwarded-Proto": "https",
		"CF-Connecting-IP":  "203.0.113.10",
	})
	if !httpsCookie.HttpOnly || httpsCookie.SameSite != http.SameSiteLaxMode || !httpsCookie.Secure || httpsCookie.MaxAge != int(SessionTTL.Seconds()) {
		t.Fatalf("unexpected HTTPS session cookie flags: %+v", httpsCookie)
	}

	// CF-Visitor HTTPS detection also sets Secure=true
	cfCookie := loginForCookie(t, wc.Handler(), "console.example.com", passcode, map[string]string{
		"CF-Visitor": `{"scheme":"https"}`,
	})
	if !cfCookie.Secure {
		t.Fatalf("expected Secure cookie when CF-Visitor indicates https")
	}

	// Plain HTTP loopback sets Secure=false
	httpCookie := loginForCookie(t, wc.Handler(), fmt.Sprintf("127.0.0.1:%d", port), passcode, nil)
	if httpCookie.Secure {
		t.Fatalf("expected Secure=false on plain HTTP loopback")
	}

	// Already-authenticated GET /_colabone_web/login redirects 302 to /
	authedLoginReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil)
	authedLoginReq.AddCookie(httpCookie)
	authedLoginRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(authedLoginRec, authedLoginReq)
	if authedLoginRec.Code != http.StatusFound || authedLoginRec.Header().Get("Location") != "/" {
		t.Fatalf("authenticated GET /_colabone_web/login expected 302 to /, got %d loc=%q", authedLoginRec.Code, authedLoginRec.Header().Get("Location"))
	}

	// 3. Login tickets: reusable within 60s (default), optional single-use, preview-bot immunity, and expiration
	reusableTicket, err := wc.CreateLoginTicket(false)
	if err != nil {
		t.Fatalf("CreateLoginTicket(false) failed: %v", err)
	}
	if reusableTicket.SingleUse || !reusableTicket.UsesPublicHost || !strings.HasPrefix(reusableTicket.URL, "https://console.example.com/_colabone_web/redeem?ticket=") {
		t.Fatalf("unexpected reusable ticket URL: %+v", reusableTicket)
	}
	if reusableTicket.TTLSeconds != int(LoginTicketTTL.Seconds()) {
		t.Fatalf("unexpected TTLSeconds: %d", reusableTicket.TTLSeconds)
	}

	ru, _ := url.Parse(reusableTicket.URL)
	reusableReq1 := httptest.NewRequest(http.MethodGet, ru.RequestURI(), nil)
	reusableReq1.Host = ru.Host
	reusableReq1.Header.Set("X-Forwarded-Proto", "https")
	reusableRec1 := httptest.NewRecorder()
	wc.Handler().ServeHTTP(reusableRec1, reusableReq1)
	if reusableRec1.Code != http.StatusFound || reusableRec1.Header().Get("Location") != "/" {
		t.Fatalf("reusable redeem #1 expected 302 to /, got %d location=%q", reusableRec1.Code, reusableRec1.Header().Get("Location"))
	}
	if reusableRec1.Header().Get("Cache-Control") != "no-store" || len(reusableRec1.Result().Cookies()) == 0 {
		t.Fatalf("reusable redeem #1 missing no-store or session cookie")
	}
	// A second unauthenticated device/browser can redeem the same reusable link within 60s
	reusableRec2 := httptest.NewRecorder()
	wc.Handler().ServeHTTP(reusableRec2, reusableReq1)
	if reusableRec2.Code != http.StatusFound || len(reusableRec2.Result().Cookies()) == 0 {
		t.Fatalf("reusable redeem #2 expected 302 with session cookie, got %d", reusableRec2.Code)
	}
	// An already-authenticated browser tapping the link again redirects cleanly without minting a duplicate session
	sessionsBefore := wc.State().ActiveSessions
	authedRedeemReq := httptest.NewRequest(http.MethodGet, ru.RequestURI(), nil)
	authedRedeemReq.Host = ru.Host
	authedRedeemReq.AddCookie(reusableRec1.Result().Cookies()[0])
	authedRedeemRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(authedRedeemRec, authedRedeemReq)
	if authedRedeemRec.Code != http.StatusFound || wc.State().ActiveSessions != sessionsBefore {
		t.Fatalf("already-authenticated redeem should redirect without adding session: code=%d before=%d after=%d", authedRedeemRec.Code, sessionsBefore, wc.State().ActiveSessions)
	}

	// Single-use ticket: preview crawlers (TelegramBot / prefetch) must NOT consume it or mint sessions
	singleTicket, err := wc.CreateLoginTicket(true)
	if err != nil {
		t.Fatalf("CreateLoginTicket(true) failed: %v", err)
	}
	if !singleTicket.SingleUse {
		t.Fatalf("expected SingleUse=true")
	}
	u, _ := url.Parse(singleTicket.URL)
	sessionsBeforeBot := wc.State().ActiveSessions
	botReq := httptest.NewRequest(http.MethodGet, u.RequestURI(), nil)
	botReq.Host = u.Host
	botReq.Header.Set("User-Agent", "TelegramBot (like TwitterBot)")
	botRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(botRec, botReq)
	if botRec.Code != http.StatusOK || len(botRec.Result().Cookies()) != 0 || wc.State().ActiveSessions != sessionsBeforeBot {
		t.Fatalf("TelegramBot preview should return 200 without cookie/session: code=%d cookies=%d", botRec.Code, len(botRec.Result().Cookies()))
	}

	prefetchReq := httptest.NewRequest(http.MethodGet, u.RequestURI(), nil)
	prefetchReq.Host = u.Host
	prefetchReq.Header.Set("Sec-Purpose", "prefetch")
	prefetchRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(prefetchRec, prefetchReq)
	if prefetchRec.Code != http.StatusOK || len(prefetchRec.Result().Cookies()) != 0 {
		t.Fatalf("prefetch request should not consume single-use ticket: code=%d", prefetchRec.Code)
	}

	// First real browser redemption succeeds after bots/prefetch
	redeemReq := httptest.NewRequest(http.MethodGet, u.RequestURI(), nil)
	redeemReq.Host = u.Host
	redeemReq.Header.Set("X-Forwarded-Proto", "https")
	redeemRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(redeemRec, redeemReq)
	if redeemRec.Code != http.StatusFound || redeemRec.Header().Get("Location") != "/" {
		t.Fatalf("single-use redeem expected 302 to /, got %d location=%q", redeemRec.Code, redeemRec.Header().Get("Location"))
	}
	if len(redeemRec.Result().Cookies()) == 0 {
		t.Fatalf("single-use redeem expected session cookie")
	}

	// Reusing the exact same single-use ticket must fail with 401 + expired notice
	reuseRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(reuseRec, redeemReq)
	if reuseRec.Code != http.StatusUnauthorized || !strings.Contains(reuseRec.Body.String(), "expired") {
		t.Fatalf("reused single-use ticket expected 401 with expired notice, got %d", reuseRec.Code)
	}

	// Reusable ticket also expires cleanly after 60s
	ticket2, err := wc.CreateLoginTicket(false)
	if err != nil {
		t.Fatal(err)
	}
	clk.Advance(LoginTicketTTL + time.Second)
	u2, _ := url.Parse(ticket2.LocalURL)
	expReq := httptest.NewRequest(http.MethodGet, u2.RequestURI(), nil)
	expReq.Host = u2.Host
	expRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(expRec, expReq)
	if expRec.Code != http.StatusUnauthorized {
		t.Fatalf("expired reusable ticket expected 401, got %d", expRec.Code)
	}

	// 4. Logout clears session and expires cookie (with CSRF check)
	badLogout := httptest.NewRequest(http.MethodPost, "http://127.0.0.1/_colabone_web/logout", nil)
	badLogout.AddCookie(httpCookie)
	badLogoutRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(badLogoutRec, badLogout)
	if badLogoutRec.Code != http.StatusForbidden {
		t.Fatalf("logout without client header expected 403, got %d", badLogoutRec.Code)
	}

	goodLogout := httptest.NewRequest(http.MethodPost, "http://127.0.0.1/_colabone_web/logout", nil)
	goodLogout.Header.Set(ClientHeaderName, ClientHeaderValue)
	goodLogout.AddCookie(httpCookie)
	goodLogoutRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(goodLogoutRec, goodLogout)
	if goodLogoutRec.Code != http.StatusOK {
		t.Fatalf("logout expected 200, got %d", goodLogoutRec.Code)
	}
	cleared := false
	for _, c := range goodLogoutRec.Result().Cookies() {
		if c.Name == SessionCookieName && c.MaxAge < 0 {
			cleared = true
		}
	}
	if !cleared {
		t.Fatalf("expected logout to expire %s cookie", SessionCookieName)
	}

	// 5. Idle session expires after SessionTTL (400 days without renewal)
	clk.Advance(SessionTTL + time.Second)
	expSessReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	expSessReq.AddCookie(httpsCookie)
	expSessRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(expSessRec, expSessReq)
	if expSessRec.Code != http.StatusUnauthorized {
		t.Fatalf("expected idle session expired after SessionTTL (401), got %d", expSessRec.Code)
	}
}

func TestPersistedSessionsSurviveRestartSlidingRenewalAndRevocation(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clk := newFakeClock(time.Date(2026, 11, 25, 12, 0, 0, 0, time.UTC))

	newInstance := func() *ColabOneWebConsole {
		return NewColabOneWebConsole(ColabOneWebConsoleOptions{
			ConfigDir: dir,
			Vault:     vault,
			Now:       clk.Now,
			CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
				return `{"ok":true}`, nil
			},
		})
	}

	wc1 := newInstance()
	port := reserveFreePort(t)
	if _, err := wc1.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	}); err != nil {
		t.Fatalf("enable wc1 failed: %v", err)
	}
	passcode, err := wc1.Passcode()
	if err != nil {
		t.Fatal(err)
	}

	// Session 1 via passcode login (including trimmed whitespace around pasted passcode)
	cookie1 := loginForCookie(t, wc1.Handler(), fmt.Sprintf("127.0.0.1:%d", port), "  "+passcode+"\n", nil)
	if cookie1.MaxAge != int(SessionTTL.Seconds()) {
		t.Fatalf("expected long-lived cookie MaxAge=%d, got %d", int(SessionTTL.Seconds()), cookie1.MaxAge)
	}

	// Session 2 via quick login ticket
	ticket, err := wc1.CreateLoginTicket(false)
	if err != nil {
		t.Fatal(err)
	}
	u, _ := url.Parse(ticket.LocalURL)
	redeemReq := httptest.NewRequest(http.MethodGet, u.RequestURI(), nil)
	redeemReq.Host = u.Host
	redeemRec := httptest.NewRecorder()
	wc1.Handler().ServeHTTP(redeemRec, redeemReq)
	if redeemRec.Code != http.StatusFound || len(redeemRec.Result().Cookies()) == 0 {
		t.Fatalf("redeem expected 302 with session cookie, got %d", redeemRec.Code)
	}
	cookie2 := redeemRec.Result().Cookies()[0]

	if got := wc1.State().ActiveSessions; got != 2 {
		t.Fatalf("expected 2 active sessions before restart, got %d", got)
	}

	// Simulate app shutdown and restart: Close() must NOT wipe persisted sessions
	wc1.Close()

	wc2 := newInstance()
	defer wc2.Close()
	if got := wc2.State().ActiveSessions; got != 2 {
		t.Fatalf("expected 2 persisted sessions restored on restart, got %d", got)
	}
	if err := wc2.StartIfEnabled(); err != nil {
		t.Fatalf("StartIfEnabled after restart failed: %v", err)
	}

	// Both cookies authenticate immediately after restart without re-login
	for idx, c := range []*http.Cookie{cookie1, cookie2} {
		req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/snapshot", nil)
		req.AddCookie(c)
		rec := httptest.NewRecorder()
		wc2.Handler().ServeHTTP(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("cookie%d expected 200 after restart, got %d", idx+1, rec.Code)
		}
		if len(rec.Result().Cookies()) != 0 {
			t.Fatalf("cookie%d should not emit redundant Set-Cookie within renewal interval", idx+1)
		}
	}

	// Sliding renewal: advance 200 days, use cookie1 -> renews cookie + persisted expiry
	clk.Advance(200 * 24 * time.Hour)
	renewReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	renewReq.AddCookie(cookie1)
	renewRec := httptest.NewRecorder()
	wc2.Handler().ServeHTTP(renewRec, renewReq)
	if renewRec.Code != http.StatusOK {
		t.Fatalf("cookie1 after 200d expected 200, got %d", renewRec.Code)
	}
	var refreshedCookie *http.Cookie
	for _, c := range renewRec.Result().Cookies() {
		if c.Name == SessionCookieName {
			refreshedCookie = c
		}
	}
	if refreshedCookie == nil || refreshedCookie.Value != cookie1.Value || refreshedCookie.MaxAge != int(SessionTTL.Seconds()) {
		t.Fatalf("expected refreshed session cookie after 200d, got %+v", refreshedCookie)
	}

	// Advance another 250 days (450d total > 400d SessionTTL) and restart again:
	// cookie1 stayed active so it survives; idle cookie2 expires.
	clk.Advance(250 * 24 * time.Hour)
	wc2.Close()

	wc3 := newInstance()
	defer wc3.Close()
	if got := wc3.State().ActiveSessions; got != 1 {
		t.Fatalf("expected only renewed cookie1 to survive 450d across restart, got %d", got)
	}
	req1 := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	req1.AddCookie(cookie1)
	rec1 := httptest.NewRecorder()
	wc3.Handler().ServeHTTP(rec1, req1)
	if rec1.Code != http.StatusOK {
		t.Fatalf("renewed cookie1 expected 200 at 450d after restart, got %d", rec1.Code)
	}
	req2 := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	req2.AddCookie(cookie2)
	rec2 := httptest.NewRecorder()
	wc3.Handler().ServeHTTP(rec2, req2)
	if rec2.Code != http.StatusUnauthorized {
		t.Fatalf("idle cookie2 expected 401 at 450d, got %d", rec2.Code)
	}

	// Explicit logout removes session from vault across restarts
	logoutReq := httptest.NewRequest(http.MethodPost, "http://127.0.0.1/_colabone_web/logout", nil)
	logoutReq.Header.Set(ClientHeaderName, ClientHeaderValue)
	logoutReq.AddCookie(cookie1)
	logoutRec := httptest.NewRecorder()
	wc3.Handler().ServeHTTP(logoutRec, logoutReq)
	if logoutRec.Code != http.StatusOK {
		t.Fatalf("logout expected 200, got %d", logoutRec.Code)
	}
	wc3.Close()

	wc4 := newInstance()
	defer wc4.Close()
	if got := wc4.State().ActiveSessions; got != 0 {
		t.Fatalf("expected 0 sessions after logout + restart, got %d", got)
	}

	// RevokeSessions clears persisted sessions across restarts
	cRevoke := loginForCookie(t, wc4.Handler(), fmt.Sprintf("127.0.0.1:%d", port), passcode, nil)
	wc4.RevokeSessions()
	wc4.Close()

	wc5 := newInstance()
	defer wc5.Close()
	if wc5.State().ActiveSessions != 0 {
		t.Fatalf("expected 0 sessions after RevokeSessions + restart")
	}
	rRevoked := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	rRevoked.AddCookie(cRevoke)
	wRevoked := httptest.NewRecorder()
	wc5.Handler().ServeHTTP(wRevoked, rRevoked)
	if wRevoked.Code != http.StatusUnauthorized {
		t.Fatalf("expected revoked session to remain 401 after restart, got %d", wRevoked.Code)
	}

	// Out-of-band passcode replacement in vault invalidates previously persisted sessions
	_ = loginForCookie(t, wc5.Handler(), fmt.Sprintf("127.0.0.1:%d", port), passcode, nil)
	// Calling persistSessions() after Close() must NEVER wipe VaultSessionsKey
	wc5.Close()
	wc5.persistSessions()
	wc5Check := newInstance()
	if wc5Check.State().ActiveSessions != 1 {
		wc5Check.Close()
		t.Fatalf("expected post-Close persistSessions() to preserve vault sessions, got %d", wc5Check.State().ActiveSessions)
	}
	// Explicitly disabling Web Console clears persisted sessions across restarts
	if _, err := wc5Check.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(false)}); err != nil {
		wc5Check.Close()
		t.Fatalf("disable wc5Check failed: %v", err)
	}
	wc5Check.Close()
	wcDisabled := newInstance()
	if wcDisabled.State().ActiveSessions != 0 {
		wcDisabled.Close()
		t.Fatalf("expected 0 sessions after disable + restart, got %d", wcDisabled.State().ActiveSessions)
	}
	// Re-enable, create a session, replace passcode out-of-band, and confirm rejection
	if _, err := wcDisabled.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(true), Port: intPtr(port)}); err != nil {
		wcDisabled.Close()
		t.Fatalf("re-enable failed: %v", err)
	}
	_ = loginForCookie(t, wcDisabled.Handler(), fmt.Sprintf("127.0.0.1:%d", port), passcode, nil)
	wcDisabled.Close()
	if err := vault.Set(VaultPasscodeKey, "brand_new_out_of_band_passcode"); err != nil {
		t.Fatal(err)
	}
	wc6 := newInstance()
	defer wc6.Close()
	if wc6.State().ActiveSessions != 0 {
		t.Fatalf("expected mismatched passcode fingerprint to reject stale persisted sessions, got %d", wc6.State().ActiveSessions)
	}
}

func TestCSRFProtectionAndAPIEndpoints(t *testing.T) {
	largeSnapshot := `{"status":"ready","padding":"` + strings.Repeat("colabone-", 300) + `"}`
	type bridgeCallRecord struct {
		method  string
		payload map[string]any
	}
	var bridgeCalls []bridgeCallRecord
	var bridgeMu sync.Mutex

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  t.TempDir(),
		Vault:      newMemoryVault(),
		AppVersion: "0.9.5",
		CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
			bridgeMu.Lock()
			bridgeCalls = append(bridgeCalls, bridgeCallRecord{method: method, payload: payload})
			bridgeMu.Unlock()
			switch method {
			case "snapshot":
				return largeSnapshot, nil
			case "models.list":
				return `{"models":["qwen"]}`, nil
			case "api.tunnel_token", "comfyui.canvas.tunnel_token":
				return `{"token":"eyJtunnel"}`, nil
			case "settings.assign_proxy.test":
				return `{"proxy":"socks5://proxy.example:1080","latency_ms":42}`, nil
			case "notifications.test":
				ch, _ := payload["channel"].(string)
				return fmt.Sprintf(`{"ok":true,"channel":%q}`, ch), nil
			case "slow.op":
				return "", context.DeadlineExceeded
			case "bad.op":
				return "", errors.New("boom")
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	// Unauthenticated API endpoints return 401
	for _, ep := range []struct{ method, path string }{
		{http.MethodGet, "/api/web/capabilities"},
		{http.MethodGet, "/api/snapshot"},
		{http.MethodPost, "/api/command"},
		{http.MethodGet, "/api/outputs/0123456789abcdef0123456789abcdef/download"},
	} {
		req := httptest.NewRequest(ep.method, "http://127.0.0.1:3232"+ep.path, nil)
		rec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rec, req)
		if rec.Code != http.StatusUnauthorized {
			t.Fatalf("unauthenticated %s %s expected 401, got %d", ep.method, ep.path, rec.Code)
		}
		if rec.Header().Get("Access-Control-Allow-Origin") != "" {
			t.Fatalf("must never emit Access-Control-Allow-Origin")
		}
	}

	// Capabilities payload
	capReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/web/capabilities", nil)
	capReq.AddCookie(cookie)
	capRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(capRec, capReq)
	if capRec.Code != http.StatusOK {
		t.Fatalf("capabilities expected 200, got %d", capRec.Code)
	}
	var caps ColabOneWebCapabilities
	if err := json.Unmarshal(capRec.Body.Bytes(), &caps); err != nil {
		t.Fatal(err)
	}
	if caps.Runtime != "web" || caps.Version != "0.9.5" || !caps.CanDownloadOutput ||
		!caps.CanManageWorkflowShares || !caps.CanRevealTunnelTokens || !caps.CanTestSavedAssignProxy ||
		caps.CanOpenNativeCanvasWindow || caps.CanStandaloneLogWindow || caps.CanManageWebConsole ||
		caps.CanManageCloseBehavior || caps.CanManageShortcuts || caps.CanSelfUpdate ||
		caps.CanMigrate || caps.CanRevealHostSecrets || caps.CanLoopbackOAuth {
		t.Fatalf("unexpected capabilities: %+v", caps)
	}

	// Snapshot: ETag + gzip + 304 Not Modified
	snapReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/snapshot", nil)
	snapReq.AddCookie(cookie)
	snapReq.Header.Set("Accept-Encoding", "gzip, deflate")
	snapRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(snapRec, snapReq)
	if snapRec.Code != http.StatusOK {
		t.Fatalf("snapshot expected 200, got %d", snapRec.Code)
	}
	etag := snapRec.Header().Get("ETag")
	if !strings.HasPrefix(etag, `"sha256-`) {
		t.Fatalf("expected sha256 ETag, got %q", etag)
	}
	if snapRec.Header().Get("Content-Encoding") != "gzip" {
		t.Fatalf("expected gzip-compressed large snapshot")
	}
	gzr, err := gzip.NewReader(bytes.NewReader(snapRec.Body.Bytes()))
	if err != nil {
		t.Fatal(err)
	}
	unzipped, err := io.ReadAll(gzr)
	_ = gzr.Close()
	if err != nil || string(unzipped) != largeSnapshot {
		t.Fatalf("gzipped snapshot mismatch: err=%v len=%d", err, len(unzipped))
	}

	// If-None-Match returns 304
	snap304Req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/snapshot", nil)
	snap304Req.AddCookie(cookie)
	snap304Req.Header.Set("If-None-Match", etag)
	snap304Rec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(snap304Rec, snap304Req)
	if snap304Rec.Code != http.StatusNotModified || snap304Rec.Body.Len() != 0 {
		t.Fatalf("expected 304 empty body, got %d len=%d", snap304Rec.Code, snap304Rec.Body.Len())
	}

	// CSRF checks on /api/command
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		PublicOrigin: strPtr("https://console.example.com"),
	}); err != nil {
		t.Fatal(err)
	}
	cmdPost := func(host, body string, headers map[string]string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodPost, "http://"+host+"/api/command", strings.NewReader(body))
		r.Host = host
		r.RemoteAddr = "127.0.0.1:54321"
		r.AddCookie(cookie)
		for k, v := range headers {
			r.Header.Set(k, v)
		}
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}

	// Missing X-ColabOne-Client -> 403
	if w := cmdPost("127.0.0.1:3232", `{"action":"models.list"}`, nil); w.Code != http.StatusForbidden {
		t.Fatalf("missing client header expected 403, got %d", w.Code)
	}
	// Mismatched Origin -> 403
	if w := cmdPost("127.0.0.1:3232", `{"action":"models.list"}`, map[string]string{
		ClientHeaderName: ClientHeaderValue,
		"Origin":         "https://evil.example.com",
	}); w.Code != http.StatusForbidden {
		t.Fatalf("mismatched Origin expected 403, got %d", w.Code)
	}
	// Sec-Fetch-Site: cross-site -> 403
	if w := cmdPost("127.0.0.1:3232", `{"action":"models.list"}`, map[string]string{
		ClientHeaderName: ClientHeaderValue,
		"Sec-Fetch-Site": "cross-site",
	}); w.Code != http.StatusForbidden {
		t.Fatalf("cross-site Sec-Fetch-Site expected 403, got %d", w.Code)
	}
	// Mismatched scheme Origin (http Origin on https forwarded request) -> 403
	if w := cmdPost("console.example.com", `{"action":"models.list"}`, map[string]string{
		ClientHeaderName:    ClientHeaderValue,
		"Origin":            "http://console.example.com",
		"X-Forwarded-Proto": "https",
	}); w.Code != http.StatusForbidden {
		t.Fatalf("scheme-mismatched Origin expected 403, got %d", w.Code)
	}
	// Default HTTPS port normalization: Origin https://console.example.com matches Host console.example.com:443
	if w := cmdPost("console.example.com:443", `{"action":"models.list"}`, map[string]string{
		ClientHeaderName:    ClientHeaderValue,
		"Origin":            "https://console.example.com",
		"Sec-Fetch-Site":    "same-origin",
		"X-Forwarded-Proto": "https",
	}); w.Code != http.StatusOK || w.Body.String() != `{"models":["qwen"]}` {
		t.Fatalf("normalized HTTPS Origin expected 200, got %d body=%q", w.Code, w.Body.String())
	}

	// Command blocklist enforcement (none of these should hit CallBridge)
	bridgeMu.Lock()
	callsBeforeBlocklist := len(bridgeCalls)
	bridgeMu.Unlock()

	blockedCases := map[string]string{
		"desktop.shortcuts":     "该桌面专属操作仅支持在宿主机客户端执行",
		"settings.hf_token":     "为保护本机凭据安全，网页控制台禁止读取明文密钥或代理配置",
		"settings.assign_proxy": "为保护本机凭据安全，网页控制台禁止读取明文密钥或代理配置",
		"notifications.secret":  "为保护本机凭据安全，网页控制台禁止读取明文密钥或代理配置",
		"auth.colab.auto":       "网页控制台不支持本机回环自动登录，请使用手动授权登录",
	}
	for action, wantMsg := range blockedCases {
		w := cmdPost("127.0.0.1:3232", fmt.Sprintf(`{"action":%q}`, action), map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusForbidden {
			t.Fatalf("blocked action %q expected 403, got %d", action, w.Code)
		}
		var errBody map[string]string
		if err := json.Unmarshal(w.Body.Bytes(), &errBody); err != nil || errBody["error"] != wantMsg {
			t.Fatalf("blocked action %q expected error %q, got %q", action, wantMsg, w.Body.String())
		}
	}

	// settings.assign_proxy.test rejects inline/arbitrary proxy URLs in web mode (SSRF guard)
	for _, inlineBody := range []string{
		`{"action":"settings.assign_proxy.test","payload":{"assign_proxy":"http://127.0.0.1:8080"}}`,
		`{"action":"settings.assign_proxy.test","payload":{"Assign_Proxy":"http://127.0.0.1:8080"}}`,
		`{"action":"settings.assign_proxy.test","payload":{"url":"http://169.254.169.254"}}`,
		`{"action":"settings.assign_proxy.test","payload":{"assign_proxy":123}}`,
	} {
		w := cmdPost("127.0.0.1:3232", inlineBody, map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusForbidden {
			t.Fatalf("inline settings.assign_proxy.test %s expected 403, got %d", inlineBody, w.Code)
		}
		var errBody map[string]string
		if err := json.Unmarshal(w.Body.Bytes(), &errBody); err != nil || errBody["error"] != errWebAssignProxyTestSavedOnly {
			t.Fatalf("inline settings.assign_proxy.test expected %q, got %q", errWebAssignProxyTestSavedOnly, w.Body.String())
		}
	}

	// notifications.test rejects inline URLs/hosts/credentials, extra keys, and unknown channels (SSRF guard)
	for _, badNotifBody := range []string{
		`{"action":"notifications.test"}`,
		`{"action":"notifications.test","payload":{}}`,
		`{"action":"notifications.test","payload":{"channel":""}}`,
		`{"action":"notifications.test","payload":{"channel":"webhook"}}`,
		`{"action":"notifications.test","payload":{"channel":123}}`,
		`{"action":"notifications.test","payload":{"Channel":"telegram"}}`,
		`{"action":"notifications.test","payload":{"channel":"telegram","bot_token":"123:abc"}}`,
		`{"action":"notifications.test","payload":{"channel":"telegram","api_base_url":"http://127.0.0.1:8080"}}`,
		`{"action":"notifications.test","payload":{"channel":"telegram","proxy_url":"http://127.0.0.1:8080"}}`,
		`{"action":"notifications.test","payload":{"channel":"bark","server_url":"http://169.254.169.254"}}`,
		`{"action":"notifications.test","payload":{"channel":"email","smtp_host":"127.0.0.1"}}`,
		`{"action":"notifications.test","payload":{"channel":"system","extra":""}}`,
	} {
		w := cmdPost("127.0.0.1:3232", badNotifBody, map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusForbidden {
			t.Fatalf("unsafe notifications.test %s expected 403, got %d", badNotifBody, w.Code)
		}
		var errBody map[string]string
		if err := json.Unmarshal(w.Body.Bytes(), &errBody); err != nil || errBody["error"] != errWebNotificationTestSavedOnly {
			t.Fatalf("unsafe notifications.test expected %q, got %q", errWebNotificationTestSavedOnly, w.Body.String())
		}
	}

	// notifications.save rejects network destinations, URLs, proxies, hosts, ports, credentials, and unknown keys (SSRF guard)
	for _, badSaveBody := range []string{
		`{"action":"notifications.save","payload":{"bark":{"server_url":"http://127.0.0.1:8080"}}}`,
		`{"action":"notifications.save","payload":{"bark":{"endpoint_url":"http://169.254.169.254/key"}}}`,
		`{"action":"notifications.save","payload":{"bark":{"device_key":"secret"}}}`,
		`{"action":"notifications.save","payload":{"bark":{"clear_device_key":true}}}`,
		`{"action":"notifications.save","payload":{"bark":{"group":"g"}}}`,
		`{"action":"notifications.save","payload":{"bark":{"sound":"alarm"}}}`,
		`{"action":"notifications.save","payload":{"bark":{"level":"active"}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"api_base_url":"http://127.0.0.1:8080"}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"proxy_url":"http://127.0.0.1:8080"}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"clear_proxy":true}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"bot_token":"123:abc"}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"clear_bot_token":true}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"chat_id":"12345"}}}`,
		`{"action":"notifications.save","payload":{"email":{"smtp_host":"127.0.0.1"}}}`,
		`{"action":"notifications.save","payload":{"email":{"smtp_port":25}}}`,
		`{"action":"notifications.save","payload":{"email":{"security":"none"}}}`,
		`{"action":"notifications.save","payload":{"email":{"username":"user@example.com"}}}`,
		`{"action":"notifications.save","payload":{"email":{"password":"secret"}}}`,
		`{"action":"notifications.save","payload":{"email":{"clear_password":true}}}`,
		`{"action":"notifications.save","payload":{"email":{"from_address":"a@example.com"}}}`,
		`{"action":"notifications.save","payload":{"email":{"from_name":"Bot"}}}`,
		`{"action":"notifications.save","payload":{"email":{"to_addresses":"b@example.com"}}}`,
		`{"action":"notifications.save","payload":{"system":{"clear":true}}}`,
		`{"action":"notifications.save","payload":{"bot_token":"123:abc"}}`,
		`{"action":"notifications.save","payload":{"Telegram":{"enabled":true}}}`,
		`{"action":"notifications.save","payload":{"notify_gpu":"true"}}`,
		`{"action":"notifications.save","payload":{"unknown_key":true}}`,
	} {
		w := cmdPost("127.0.0.1:3232", badSaveBody, map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusForbidden {
			t.Fatalf("unsafe notifications.save %s expected 403, got %d", badSaveBody, w.Code)
		}
		var errBody map[string]string
		if err := json.Unmarshal(w.Body.Bytes(), &errBody); err != nil || errBody["error"] != errWebNotificationSaveRestricted {
			t.Fatalf("unsafe notifications.save %s expected %q, got %q", badSaveBody, errWebNotificationSaveRestricted, w.Body.String())
		}
	}

	bridgeMu.Lock()
	if len(bridgeCalls) != callsBeforeBlocklist {
		t.Fatalf("blocked commands must never invoke CallBridge")
	}
	bridgeMu.Unlock()

	// Business-page tunnel token reads are allowed in host Web Console mode
	for _, allowedAction := range []string{"api.tunnel_token", "comfyui.canvas.tunnel_token"} {
		w := cmdPost("127.0.0.1:3232", fmt.Sprintf(`{"action":%q}`, allowedAction), map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusOK || !strings.Contains(w.Body.String(), `"eyJtunnel"`) {
			t.Fatalf("allowed action %q expected 200 token payload, got %d body=%q", allowedAction, w.Code, w.Body.String())
		}
	}

	// settings.assign_proxy.test succeeds when testing the saved proxy (empty/omitted assign_proxy)
	// and always strips payload before forwarding to the controller.
	for _, savedBody := range []string{
		`{"action":"settings.assign_proxy.test","payload":{}}`,
		`{"action":"settings.assign_proxy.test","payload":{"assign_proxy":"   "}}`,
	} {
		w := cmdPost("127.0.0.1:3232", savedBody, map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusOK || !strings.Contains(w.Body.String(), `"latency_ms":42`) {
			t.Fatalf("saved settings.assign_proxy.test %s expected 200, got %d body=%q", savedBody, w.Code, w.Body.String())
		}
		bridgeMu.Lock()
		last := bridgeCalls[len(bridgeCalls)-1]
		bridgeMu.Unlock()
		if last.method != "settings.assign_proxy.test" || len(last.payload) != 0 {
			t.Fatalf("expected stripped empty payload for settings.assign_proxy.test, got %+v", last)
		}
	}

	// notifications.test allows saved channel tests for system/telegram/bark/email and forwards a clean payload.
	for _, tc := range []struct {
		body        string
		wantChannel string
	}{
		{`{"action":"notifications.test","payload":{"channel":"system"}}`, "system"},
		{`{"action":"notifications.test","payload":{"channel":"telegram"}}`, "telegram"},
		{`{"action":"notifications.test","payload":{"channel":"bark"}}`, "bark"},
		{`{"action":"notifications.test","payload":{"channel":"email"}}`, "email"},
		{`{"action":"notifications.test","payload":{"channel":"  Telegram  "}}`, "telegram"},
	} {
		w := cmdPost("127.0.0.1:3232", tc.body, map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusOK || !strings.Contains(w.Body.String(), fmt.Sprintf(`"channel":%q`, tc.wantChannel)) {
			t.Fatalf("valid notifications.test %s expected 200 with channel %q, got %d body=%q", tc.body, tc.wantChannel, w.Code, w.Body.String())
		}
		bridgeMu.Lock()
		last := bridgeCalls[len(bridgeCalls)-1]
		bridgeMu.Unlock()
		if last.method != "notifications.test" || len(last.payload) != 1 || last.payload["channel"] != tc.wantChannel {
			t.Fatalf("expected clean payload {channel:%q} for notifications.test, got %+v", tc.wantChannel, last)
		}
	}

	// notifications.save allows safe boolean behavioral toggles and channel clear flags in Web Console mode.
	for _, safeSaveBody := range []string{
		`{"action":"notifications.save","payload":{"notify_gpu":false,"notify_task":true,"notify_alert":false,"system_only_when_unfocused":false,"remote_only_when_unfocused":true}}`,
		`{"action":"notifications.save","payload":{"system":{"enabled":false}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"enabled":true,"send_preview_image":false}}}`,
		`{"action":"notifications.save","payload":{"telegram":{"clear":true}}}`,
		`{"action":"notifications.save","payload":{"bark":{"enabled":true}}}`,
		`{"action":"notifications.save","payload":{"bark":{"clear":true}}}`,
		`{"action":"notifications.save","payload":{"email":{"enabled":false,"embed_preview_image":true,"clear":false}}}`,
	} {
		w := cmdPost("127.0.0.1:3232", safeSaveBody, map[string]string{
			ClientHeaderName: ClientHeaderValue,
		})
		if w.Code != http.StatusOK {
			t.Fatalf("safe notifications.save %s expected 200, got %d body=%q", safeSaveBody, w.Code, w.Body.String())
		}
		bridgeMu.Lock()
		last := bridgeCalls[len(bridgeCalls)-1]
		bridgeMu.Unlock()
		if last.method != "notifications.save" {
			t.Fatalf("expected bridge call for notifications.save, got %+v", last)
		}
	}

	// Bridge errors map to 400 and timeouts to 504
	if w := cmdPost("127.0.0.1:3232", `{"action":"bad.op"}`, map[string]string{ClientHeaderName: ClientHeaderValue}); w.Code != http.StatusBadRequest {
		t.Fatalf("bridge error expected 400, got %d", w.Code)
	}
	if w := cmdPost("127.0.0.1:3232", `{"action":"slow.op"}`, map[string]string{ClientHeaderName: ClientHeaderValue}); w.Code != http.StatusGatewayTimeout {
		t.Fatalf("timeout expected 504, got %d", w.Code)
	}
}

func TestOutputDownloadChunkingAndIntegrity(t *testing.T) {
	validID := "0123456789abcdef0123456789abcdef"
	payload := append([]byte("\x89PNG\r\n\x1a\n"), bytes.Repeat([]byte("pixeldata!"), 200)...)
	sum := sha256.Sum256(payload)
	digest := hex.EncodeToString(sum[:])

	mode := "ok"
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(ctx context.Context, method string, params map[string]any) (string, error) {
			if method != "comfyui.output.asset" {
				t.Fatalf("unexpected method %q", method)
			}
			offset := int(params["offset"].(int64))
			chunkSize := 512
			end := min(offset+chunkSize, len(payload))
			part := payload[offset:end]

			chunk := colabOneWebMediaChunk{
				Data:      base64.StdEncoding.EncodeToString(part),
				Size:      int64(len(payload)),
				Offset:    int64(offset),
				SHA256:    digest,
				Extension: "png",
			}
			switch mode {
			case "bad_ext":
				chunk.Extension = "svg"
			case "bad_hash":
				chunk.SHA256 = strings.Repeat("0", 64)
			case "drive_empty_hash":
				chunk.Source = "drive"
				chunk.SHA256 = ""
			case "tamper_offset":
				if offset > 0 {
					chunk.Offset = int64(offset + 1)
				}
			}
			b, _ := json.Marshal(chunk)
			return string(b), nil
		},
	})
	defer wc.Close()

	passcode, _ := wc.Passcode()
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	doDownload := func(id string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/outputs/"+id+"/download", nil)
		r.AddCookie(cookie)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}

	// Invalid IDs
	for _, badID := range []string{"short", "ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ", "0123456789abcdef0123456789abcdef/extra"} {
		if w := doDownload(badID); w.Code != http.StatusBadRequest {
			t.Fatalf("bad id %q expected 400, got %d", badID, w.Code)
		}
	}

	// HEAD preflight returns validated headers with empty body (enables zero-RAM browser streaming)
	headReq := httptest.NewRequest(http.MethodHead, "http://127.0.0.1:3232/api/outputs/"+validID+"/download", nil)
	headReq.AddCookie(cookie)
	headRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(headRec, headReq)
	if headRec.Code != http.StatusOK {
		t.Fatalf("HEAD download expected 200, got %d", headRec.Code)
	}
	if headRec.Body.Len() != 0 {
		t.Fatalf("HEAD download expected empty body, got %d bytes", headRec.Body.Len())
	}
	if headRec.Header().Get("Content-Disposition") != `attachment; filename="ColabOne-01234567.png"` ||
		headRec.Header().Get("Content-Type") != "image/png" ||
		headRec.Header().Get("Content-Length") != fmt.Sprintf("%d", len(payload)) {
		t.Fatalf("unexpected HEAD download headers: %v", headRec.Header())
	}

	// HEAD invalid ID returns 400 with percent-encoded X-ColabOne-Error and empty body
	badHeadReq := httptest.NewRequest(http.MethodHead, "http://127.0.0.1:3232/api/outputs/short/download", nil)
	badHeadReq.AddCookie(cookie)
	badHeadRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(badHeadRec, badHeadReq)
	if badHeadRec.Code != http.StatusBadRequest || badHeadRec.Body.Len() != 0 {
		t.Fatalf("bad HEAD expected 400 empty body, got %d len=%d", badHeadRec.Code, badHeadRec.Body.Len())
	}
	decodedHeadErr, decErr := url.PathUnescape(badHeadRec.Header().Get("X-ColabOne-Error"))
	if decErr != nil || decodedHeadErr != "输出文件 ID 无效" {
		t.Fatalf("unexpected X-ColabOne-Error header: %q (decoded %q, err %v)", badHeadRec.Header().Get("X-ColabOne-Error"), decodedHeadErr, decErr)
	}

	// Multi-chunk happy path
	w := doDownload(validID)
	if w.Code != http.StatusOK {
		t.Fatalf("valid download expected 200, got %d: %s", w.Code, w.Body.String())
	}
	if w.Header().Get("Content-Type") != "image/png" {
		t.Fatalf("unexpected Content-Type: %q", w.Header().Get("Content-Type"))
	}
	wantDisp := `attachment; filename="ColabOne-01234567.png"`
	if w.Header().Get("Content-Disposition") != wantDisp {
		t.Fatalf("unexpected Content-Disposition: %q, want %q", w.Header().Get("Content-Disposition"), wantDisp)
	}
	if !bytes.Equal(w.Body.Bytes(), payload) {
		t.Fatalf("downloaded bytes mismatch: got %d want %d", w.Body.Len(), len(payload))
	}

	// Drive export with empty SHA-256 allowed
	mode = "drive_empty_hash"
	w = doDownload(validID)
	if w.Code != http.StatusOK || !bytes.Equal(w.Body.Bytes(), payload) {
		t.Fatalf("drive empty hash expected 200, got %d", w.Code)
	}

	// Disallowed extension -> 502
	mode = "bad_ext"
	if w = doDownload(validID); w.Code != http.StatusBadGateway {
		t.Fatalf("bad extension expected 502, got %d", w.Code)
	}

	// Hash mismatch -> 502
	mode = "bad_hash"
	if w = doDownload(validID); w.Code != http.StatusBadGateway {
		t.Fatalf("hash mismatch expected 502, got %d", w.Code)
	}

	// Offset tamper mid-stream -> 502
	mode = "tamper_offset"
	if w = doDownload(validID); w.Code != http.StatusBadGateway {
		t.Fatalf("offset tamper expected 502, got %d", w.Code)
	}
}

func TestOutputMediaStreamingEndpointAuthAndRange(t *testing.T) {
	validID := "0123456789abcdef0123456789abcdef"
	payload := []byte("WEBCONSOLE-VIDEO-STREAM-PAYLOAD-0123456789")

	var gotRange string
	var gotMethod string
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  t.TempDir(),
		Vault:      newMemoryVault(),
		FrontendFS: sampleFrontendFS,
		ServeOutputMedia: func(ctx context.Context, rw http.ResponseWriter, r *http.Request, id string) {
			gotRange = r.Header.Get("Range")
			gotMethod = r.Method
			rw.Header().Set("Content-Type", "video/mp4")
			rw.Header().Set("Accept-Ranges", "bytes")
			if r.Method == http.MethodHead {
				rw.Header().Set("Content-Length", fmt.Sprintf("%d", len(payload)))
				rw.WriteHeader(http.StatusOK)
				return
			}
			rw.Header().Set("Content-Range", fmt.Sprintf("bytes 0-15/%d", len(payload)))
			rw.Header().Set("Content-Length", "16")
			rw.WriteHeader(http.StatusPartialContent)
			_, _ = rw.Write(payload[:16])
		},
	})
	defer wc.Close()

	// Unauthenticated GET/HEAD must be rejected with 401.
	unauthReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/outputs/"+validID+"/media", nil)
	unauthRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(unauthRec, unauthReq)
	if unauthRec.Code != http.StatusUnauthorized {
		t.Fatalf("unauthenticated media expected 401, got %d", unauthRec.Code)
	}

	passcode, _ := wc.Passcode()
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	// Invalid ID -> 400
	badReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/outputs/bad-id/media", nil)
	badReq.AddCookie(cookie)
	badRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(badRec, badReq)
	if badRec.Code != http.StatusBadRequest {
		t.Fatalf("invalid media id expected 400, got %d", badRec.Code)
	}

	// Authenticated HEAD
	headReq := httptest.NewRequest(http.MethodHead, "http://127.0.0.1:3232/api/outputs/"+validID+"/media", nil)
	headReq.AddCookie(cookie)
	headRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(headRec, headReq)
	if headRec.Code != http.StatusOK || gotMethod != http.MethodHead || headRec.Header().Get("Accept-Ranges") != "bytes" {
		t.Fatalf("HEAD media failed: code=%d method=%q headers=%#v", headRec.Code, gotMethod, headRec.Header())
	}

	// Authenticated Range GET -> 206 Partial Content
	getReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/api/outputs/"+validID+"/media", nil)
	getReq.Header.Set("Range", "bytes=0-15")
	getReq.AddCookie(cookie)
	getRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(getRec, getReq)
	if getRec.Code != http.StatusPartialContent || gotRange != "bytes=0-15" || getRec.Body.String() != string(payload[:16]) {
		t.Fatalf("GET Range media failed: code=%d range=%q body=%q", getRec.Code, gotRange, getRec.Body.String())
	}
}

func TestFrontendStaticServingSPADotfilesAndAuthRedirect(t *testing.T) {
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  t.TempDir(),
		Vault:      newMemoryVault(),
		FrontendFS: sampleFrontendFS,
	})
	defer wc.Close()

	// Unauthenticated HTML / extensionless routes redirect to login
	for _, p := range []string{"/", "/settings", "/workflows/run"} {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232"+p, nil)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusFound || w.Header().Get("Location") != "/_colabone_web/login" {
			t.Fatalf("unauthenticated %s expected 302 to login, got %d loc=%q", p, w.Code, w.Header().Get("Location"))
		}
	}

	// Unauthenticated asset fetch returns 401
	assetReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/app.js", nil)
	assetReq.Header.Set("Accept", "*/*")
	assetRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(assetRec, assetReq)
	if assetRec.Code != http.StatusUnauthorized {
		t.Fatalf("unauthenticated asset expected 401, got %d", assetRec.Code)
	}

	passcode, _ := wc.Passcode()
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	getAuthed := func(p string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232"+p, nil)
		r.AddCookie(cookie)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}

	// Index served with strict no-cache, no-store, must-revalidate
	idx := getAuthed("/")
	if idx.Code != http.StatusOK || idx.Header().Get("Cache-Control") != "no-cache, no-store, must-revalidate" || !strings.Contains(idx.Body.String(), "ColabOne App") {
		t.Fatalf("unexpected index response: %d cc=%q body=%q", idx.Code, idx.Header().Get("Cache-Control"), idx.Body.String())
	}

	// SPA fallback for extensionless missing route
	spa := getAuthed("/workflows/123")
	if spa.Code != http.StatusOK || !strings.Contains(spa.Body.String(), "ColabOne App") || spa.Header().Get("Cache-Control") != "no-cache, no-store, must-revalidate" {
		t.Fatalf("SPA fallback failed: %d cc=%q", spa.Code, spa.Header().Get("Cache-Control"))
	}

	// Font woff2 served with proper MIME and immutable cache
	font := getAuthed("/assets/font.woff2")
	if font.Code != http.StatusOK || font.Header().Get("Content-Type") != "font/woff2" || !strings.Contains(font.Header().Get("Cache-Control"), "immutable") {
		t.Fatalf("unexpected font response: %d ct=%q cc=%q", font.Code, font.Header().Get("Content-Type"), font.Header().Get("Cache-Control"))
	}

	// Missing file with extension returns 404 (not SPA fallback)
	if missing := getAuthed("/assets/missing.js"); missing.Code != http.StatusNotFound {
		t.Fatalf("missing asset expected 404, got %d", missing.Code)
	}

	// Dotfiles and traversal paths are blocked
	for _, unsafePath := range []string{"/.env", "/assets/.hidden", "/../secret", "/assets/%2e%2e/index.html"} {
		if w := getAuthed(unsafePath); w.Code != http.StatusNotFound {
			t.Fatalf("unsafe path %q expected 404, got %d", unsafePath, w.Code)
		}
	}

	// Nil FrontendFS returns friendly 503
	wcNil := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
	})
	defer wcNil.Close()
	pNil, _ := wcNil.Passcode()
	cNil := loginForCookie(t, wcNil.Handler(), "127.0.0.1:3232", pNil, nil)
	rNil := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/", nil)
	rNil.AddCookie(cNil)
	wNil := httptest.NewRecorder()
	wcNil.Handler().ServeHTTP(wNil, rNil)
	if wNil.Code != http.StatusServiceUnavailable {
		t.Fatalf("nil FrontendFS expected 503, got %d", wNil.Code)
	}
}

func TestStaticAssetGzipAndNoStoreIndexHeaders(t *testing.T) {
	largeJS := []byte(strings.Repeat("export const colabOnePose3D = 1234567890;\n", 120))
	largeWoff2 := bytes.Repeat([]byte("wOF2"), 600)
	bootstrapJS := []byte("console.log('bootstrap');")

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		FrontendFS: func() fs.FS {
			return fstest.MapFS{
				"index.html":                   &fstest.MapFile{Data: []byte("<!doctype html><html><body>ColabOne</body></html>")},
				"assets/vendor-three-test.js":  &fstest.MapFile{Data: largeJS},
				"assets/font-large.woff2":      &fstest.MapFile{Data: largeWoff2},
				"assets/colabone-bootstrap.js": &fstest.MapFile{Data: bootstrapJS},
			}
		},
	})
	defer wc.Close()

	passcode, _ := wc.Passcode()
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	// 1. Large JS asset compresses with gzip when requested and advertises Vary: Accept-Encoding.
	gzReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/vendor-three-test.js", nil)
	gzReq.AddCookie(cookie)
	gzReq.Header.Set("Accept-Encoding", "gzip, deflate, br")
	gzRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(gzRec, gzReq)
	if gzRec.Code != http.StatusOK {
		t.Fatalf("gzipped JS expected 200, got %d", gzRec.Code)
	}
	if gzRec.Header().Get("Content-Encoding") != "gzip" {
		t.Fatalf("expected Content-Encoding=gzip, got %q", gzRec.Header().Get("Content-Encoding"))
	}
	if gzRec.Header().Get("Vary") != "Accept-Encoding" {
		t.Fatalf("expected Vary=Accept-Encoding, got %q", gzRec.Header().Get("Vary"))
	}
	if gzRec.Header().Get("Cache-Control") != "private, max-age=31536000, immutable" {
		t.Fatalf("unexpected Cache-Control: %q", gzRec.Header().Get("Cache-Control"))
	}
	if gzRec.Body.Len() >= len(largeJS) {
		t.Fatalf("expected gzipped body smaller than raw: %d >= %d", gzRec.Body.Len(), len(largeJS))
	}
	gzr, err := gzip.NewReader(bytes.NewReader(gzRec.Body.Bytes()))
	if err != nil {
		t.Fatalf("gzip reader: %v", err)
	}
	unzipped, err := io.ReadAll(gzr)
	_ = gzr.Close()
	if err != nil || !bytes.Equal(unzipped, largeJS) {
		t.Fatalf("decompressed JS mismatch: err=%v len=%d want=%d", err, len(unzipped), len(largeJS))
	}

	// 2. Without Accept-Encoding: gzip, JS returns raw bytes while still setting Vary: Accept-Encoding.
	rawReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/vendor-three-test.js", nil)
	rawReq.AddCookie(cookie)
	rawRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(rawRec, rawReq)
	if rawRec.Code != http.StatusOK || rawRec.Header().Get("Content-Encoding") != "" || rawRec.Header().Get("Vary") != "Accept-Encoding" {
		t.Fatalf("raw JS headers unexpected: code=%d ce=%q vary=%q", rawRec.Code, rawRec.Header().Get("Content-Encoding"), rawRec.Header().Get("Vary"))
	}
	if !bytes.Equal(rawRec.Body.Bytes(), largeJS) {
		t.Fatalf("raw JS body mismatch")
	}

	// 3. HEAD request on JS returns 200 with empty body and identity encoding.
	headReq := httptest.NewRequest(http.MethodHead, "http://127.0.0.1:3232/assets/vendor-three-test.js", nil)
	headReq.AddCookie(cookie)
	headReq.Header.Set("Accept-Encoding", "gzip")
	headRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(headRec, headReq)
	if headRec.Code != http.StatusOK || headRec.Body.Len() != 0 || headRec.Header().Get("Content-Encoding") != "" {
		t.Fatalf("HEAD JS unexpected: code=%d len=%d ce=%q", headRec.Code, headRec.Body.Len(), headRec.Header().Get("Content-Encoding"))
	}

	// 4. Range request bypasses gzip and returns 206 Partial Content.
	rangeReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/vendor-three-test.js", nil)
	rangeReq.AddCookie(cookie)
	rangeReq.Header.Set("Accept-Encoding", "gzip")
	rangeReq.Header.Set("Range", "bytes=0-15")
	rangeRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(rangeRec, rangeReq)
	if rangeRec.Code != http.StatusPartialContent || rangeRec.Header().Get("Content-Encoding") != "" || rangeRec.Body.Len() != 16 {
		t.Fatalf("Range JS unexpected: code=%d ce=%q len=%d", rangeRec.Code, rangeRec.Header().Get("Content-Encoding"), rangeRec.Body.Len())
	}

	// 5. Already-compressed woff2 font is never gzipped.
	fontReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/font-large.woff2", nil)
	fontReq.AddCookie(cookie)
	fontReq.Header.Set("Accept-Encoding", "gzip")
	fontRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(fontRec, fontReq)
	if fontRec.Code != http.StatusOK || fontRec.Header().Get("Content-Encoding") != "" {
		t.Fatalf("woff2 must not be gzipped: code=%d ce=%q", fontRec.Code, fontRec.Header().Get("Content-Encoding"))
	}

	// 6. Unhashed bootstrap script uses strict no-cache, no-store, must-revalidate.
	bootReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/colabone-bootstrap.js", nil)
	bootReq.AddCookie(cookie)
	bootRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(bootRec, bootReq)
	if bootRec.Code != http.StatusOK || bootRec.Header().Get("Cache-Control") != "no-cache, no-store, must-revalidate" {
		t.Fatalf("bootstrap Cache-Control unexpected: code=%d cc=%q", bootRec.Code, bootRec.Header().Get("Cache-Control"))
	}

	// 7. Accept-Encoding: gzip;q=0 must bypass gzip cleanly.
	q0Req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/vendor-three-test.js", nil)
	q0Req.AddCookie(cookie)
	q0Req.Header.Set("Accept-Encoding", "gzip;q=0, identity")
	q0Rec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(q0Rec, q0Req)
	if q0Rec.Code != http.StatusOK || q0Rec.Header().Get("Content-Encoding") != "" || !bytes.Equal(q0Rec.Body.Bytes(), largeJS) {
		t.Fatalf("gzip;q=0 must bypass gzip: code=%d ce=%q len=%d", q0Rec.Code, q0Rec.Header().Get("Content-Encoding"), q0Rec.Body.Len())
	}

	// 8. Missing hashed asset returns 404 with Cache-Control: no-store so proxies never cache stale 404s.
	missingReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/ColabOnePose3DModal-OLDHASH.js", nil)
	missingReq.AddCookie(cookie)
	missingRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(missingRec, missingReq)
	if missingRec.Code != http.StatusNotFound || missingRec.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("missing asset 404 unexpected: code=%d cc=%q", missingRec.Code, missingRec.Header().Get("Cache-Control"))
	}

	// 9. Concurrent gzipped static asset requests exercise sync.Pool safely under -race.
	var wg sync.WaitGroup
	errCh := make(chan error, 8)
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			req := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/assets/vendor-three-test.js", nil)
			req.AddCookie(cookie)
			req.Header.Set("Accept-Encoding", "gzip")
			rec := httptest.NewRecorder()
			wc.Handler().ServeHTTP(rec, req)
			if rec.Code != http.StatusOK || rec.Header().Get("Content-Encoding") != "gzip" {
				errCh <- fmt.Errorf("concurrent gzip bad headers: code=%d ce=%q", rec.Code, rec.Header().Get("Content-Encoding"))
				return
			}
			r, err := gzip.NewReader(bytes.NewReader(rec.Body.Bytes()))
			if err != nil {
				errCh <- err
				return
			}
			out, err := io.ReadAll(r)
			_ = r.Close()
			if err != nil || !bytes.Equal(out, largeJS) {
				errCh <- fmt.Errorf("concurrent gzip body mismatch: err=%v len=%d", err, len(out))
			}
		}()
	}
	wg.Wait()
	close(errCh)
	for err := range errCh {
		t.Fatal(err)
	}

	// 10. appendVaryHeader preserves prior Vary tokens without duplicating Accept-Encoding.
	hdr := make(http.Header)
	hdr.Set("Vary", "Origin")
	appendVaryHeader(hdr, "Accept-Encoding")
	appendVaryHeader(hdr, "accept-encoding")
	if got := hdr.Get("Vary"); got != "Origin, Accept-Encoding" {
		t.Fatalf("appendVaryHeader unexpected: got %q", got)
	}
}

func TestLiveHTTPServerEndToEnd(t *testing.T) {
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  t.TempDir(),
		Vault:      newMemoryVault(),
		AppVersion: "2.0.0",
		FrontendFS: sampleFrontendFS,
		CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
			return `{"status":"ok"}`, nil
		},
	})
	defer wc.Close()

	port := reserveFreePort(t)
	st, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	})
	if err != nil {
		t.Fatalf("enable live server failed: %v", err)
	}

	ticket, err := wc.CreateLoginTicket(false)
	if err != nil {
		t.Fatalf("CreateLoginTicket failed: %v", err)
	}

	tr := &http.Transport{}
	defer tr.CloseIdleConnections()
	client := &http.Client{
		Timeout:   5 * time.Second,
		Transport: tr,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}

	resp, err := client.Get(ticket.LocalURL)
	if err != nil {
		t.Fatalf("GET redeem ticket failed: %v", err)
	}
	_, _ = io.Copy(io.Discard, resp.Body)
	_ = resp.Body.Close()
	if resp.StatusCode != http.StatusFound {
		t.Fatalf("live redeem expected 302, got %d", resp.StatusCode)
	}
	var sessionCookie *http.Cookie
	for _, c := range resp.Cookies() {
		if c.Name == SessionCookieName {
			sessionCookie = c
		}
	}
	if sessionCookie == nil {
		t.Fatalf("missing session cookie from live redeem")
	}

	// Fetch snapshot over live TCP socket with the issued cookie
	snapReq, _ := http.NewRequest(http.MethodGet, st.LocalURL+"/api/snapshot", nil)
	snapReq.AddCookie(sessionCookie)
	snapResp, err := client.Do(snapReq)
	if err != nil {
		t.Fatalf("GET /api/snapshot failed: %v", err)
	}
	snapBody, _ := io.ReadAll(snapResp.Body)
	_ = snapResp.Body.Close()
	if snapResp.StatusCode != http.StatusOK || string(snapBody) != `{"status":"ok"}` {
		t.Fatalf("unexpected live snapshot response: %d %q", snapResp.StatusCode, string(snapBody))
	}

	// If IPv6 loopback is active on this host, verify [::1]:<port> is also reachable.
	if probe6, probeErr := net.DialTimeout("tcp6", fmt.Sprintf("[::1]:%d", port), 500*time.Millisecond); probeErr == nil {
		_ = probe6.Close()
		v6Req, _ := http.NewRequest(http.MethodGet, fmt.Sprintf("http://[::1]:%d/api/snapshot", port), nil)
		v6Req.AddCookie(sessionCookie)
		v6Resp, v6Err := client.Do(v6Req)
		if v6Err != nil {
			t.Fatalf("IPv6 loopback GET /api/snapshot failed: %v", v6Err)
		}
		_, _ = io.Copy(io.Discard, v6Resp.Body)
		_ = v6Resp.Body.Close()
		if v6Resp.StatusCode != http.StatusOK {
			t.Fatalf("IPv6 loopback expected 200, got %d", v6Resp.StatusCode)
		}
	}
}

func TestSamePortBindModeSwapAndBoundsAndConcurrency(t *testing.T) {
	clk := newFakeClock(time.Date(2026, 11, 25, 14, 0, 0, 0, time.UTC))
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		Now:       clk.Now,
		CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	// CreateLoginTicket requires running server
	if _, err := wc.CreateLoginTicket(false); err == nil {
		t.Fatalf("expected CreateLoginTicket to fail when server is stopped")
	}

	port := reserveFreePort(t)
	st, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:  boolPtr(true),
		BindMode: strPtr(BindModeLoopback),
		Port:     intPtr(port),
	})
	if err != nil || !st.Running || st.ListenAddr != fmt.Sprintf("127.0.0.1:%d", port) {
		t.Fatalf("expected loopback running, got %+v err=%v", st, err)
	}

	// Ticket without PublicOrigin uses LocalURL
	tk, err := wc.CreateLoginTicket(false)
	if err != nil || tk.UsesPublicHost || tk.URL != tk.LocalURL {
		t.Fatalf("expected local ticket URL, got %+v err=%v", tk, err)
	}

	// Swap bind_mode on the SAME port: loopback to lan and back to loopback
	listenFn, recorded := newLoopbackRedirectListenFn()
	wc.listenFn = listenFn
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr(BindModeLAN)})
	if err != nil || !st.Running || st.ListenAddr != fmt.Sprintf("0.0.0.0:%d", port) {
		t.Fatalf("expected same-port swap to LAN, got %+v err=%v", st, err)
	}
	assertRecordedListenCall(t, recorded(), "tcp", fmt.Sprintf(":%d", port))
	st, err = wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr(BindModeLoopback)})
	if err != nil || !st.Running || st.ListenAddr != fmt.Sprintf("127.0.0.1:%d", port) {
		t.Fatalf("expected same-port swap back to loopback, got %+v err=%v", st, err)
	}
	assertRecordedListenCall(t, recorded(), "tcp4", fmt.Sprintf("127.0.0.1:%d", port))

	// Bounded session cap (max 64) evicts oldest
	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	var firstCookie *http.Cookie
	for i := 0; i < maxActiveSessions+5; i++ {
		clk.Advance(time.Second)
		c := loginForCookie(t, wc.Handler(), fmt.Sprintf("127.0.0.1:%d", port), passcode, nil)
		if i == 0 {
			firstCookie = c
		}
	}
	if got := wc.State().ActiveSessions; got != maxActiveSessions {
		t.Fatalf("expected active sessions capped at %d, got %d", maxActiveSessions, got)
	}
	reqOld := httptest.NewRequest(http.MethodGet, "http://127.0.0.1/api/web/capabilities", nil)
	reqOld.AddCookie(firstCookie)
	recOld := httptest.NewRecorder()
	wc.Handler().ServeHTTP(recOld, reqOld)
	if recOld.Code != http.StatusUnauthorized {
		t.Fatalf("expected oldest evicted session to return 401, got %d", recOld.Code)
	}

	// Bounded pending ticket cap (max 32) evicts oldest
	var firstTicket ColabOneWebConsoleTicket
	for i := 0; i < maxPendingTickets+4; i++ {
		clk.Advance(time.Millisecond)
		cur, err := wc.CreateLoginTicket(false)
		if err != nil {
			t.Fatal(err)
		}
		if i == 0 {
			firstTicket = cur
		}
	}
	uOld, _ := url.Parse(firstTicket.LocalURL)
	reqOldTk := httptest.NewRequest(http.MethodGet, uOld.RequestURI(), nil)
	reqOldTk.Host = uOld.Host
	recOldTk := httptest.NewRecorder()
	wc.Handler().ServeHTTP(recOldTk, reqOldTk)
	if recOldTk.Code != http.StatusUnauthorized {
		t.Fatalf("expected evicted oldest ticket to return 401, got %d", recOldTk.Code)
	}

	// Concurrent requests + state reads + ticket creation stay deadlock-free
	var wg sync.WaitGroup
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := 0; i < 10; i++ {
				_ = wc.State()
				_, _ = wc.CreateLoginTicket(false)
				rec := httptest.NewRecorder()
				wc.Handler().ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "http://127.0.0.1/_colabone_web/login", nil))
			}
		}()
	}
	wg.Wait()
}

func TestProxyHeaderSpoofingGlobalRateLimitAndAtomicity(t *testing.T) {
	clk := newFakeClock(time.Date(2026, 11, 25, 16, 0, 0, 0, time.UTC))
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		Now:       clk.Now,
	})
	defer wc.Close()
	wc.listInterfaceIPs = func() []netip.Addr {
		return []netip.Addr{netip.MustParseAddr("192.168.50.10")}
	}
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr(BindModeLAN)}); err != nil {
		t.Fatal(err)
	}
	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}

	// 1. Non-loopback RemoteAddr must ignore X-Forwarded-Proto and CF-Visitor (Secure stays false).
	nonLoopbackLogin := func(hdrs map[string]string) *http.Cookie {
		b, _ := json.Marshal(map[string]string{"passcode": passcode})
		r := httptest.NewRequest(http.MethodPost, "http://192.168.50.10:3232/_colabone_web/login", bytes.NewReader(b))
		r.Host = "192.168.50.10:3232"
		r.RemoteAddr = "192.168.50.99:4444"
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		for k, v := range hdrs {
			r.Header.Set(k, v)
		}
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusOK || len(w.Result().Cookies()) == 0 {
			t.Fatalf("expected 200 login, got %d body=%s", w.Code, w.Body.String())
		}
		return w.Result().Cookies()[0]
	}
	if c := nonLoopbackLogin(map[string]string{"X-Forwarded-Proto": "https"}); c.Secure {
		t.Fatal("non-loopback RemoteAddr must ignore spoofed X-Forwarded-Proto")
	}
	if c := nonLoopbackLogin(map[string]string{"CF-Visitor": `{"scheme":"https"}`}); c.Secure {
		t.Fatal("non-loopback RemoteAddr must ignore spoofed CF-Visitor")
	}

	// 2. Loopback RemoteAddr with PublicOrigin == "" must ignore CF-Visitor and CF-Connecting-IP.
	cNoPub := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, map[string]string{
		"CF-Visitor": `{"scheme":"https"}`,
	})
	if cNoPub.Secure {
		t.Fatal("CF-Visitor must be ignored when PublicOrigin is empty")
	}
	for i := 0; i < loginRateLimitMaxFailures; i++ {
		b, _ := json.Marshal(map[string]string{"passcode": "wrong"})
		r := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:3232/_colabone_web/login", bytes.NewReader(b))
		r.RemoteAddr = "127.0.0.1:54321"
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		r.Header.Set("CF-Connecting-IP", fmt.Sprintf("203.0.113.%d", i+1))
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusUnauthorized {
			t.Fatalf("attempt %d expected 401, got %d", i+1, w.Code)
		}
	}
	// Rotating CF-Connecting-IP without PublicOrigin must STILL be throttled on 127.0.0.1.
	{
		b, _ := json.Marshal(map[string]string{"passcode": passcode})
		r := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:3232/_colabone_web/login", bytes.NewReader(b))
		r.RemoteAddr = "127.0.0.1:54321"
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		r.Header.Set("CF-Connecting-IP", "203.0.113.200")
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusTooManyRequests {
			t.Fatalf("expected 429 when CF-Connecting-IP rotated without PublicOrigin, got %d", w.Code)
		}
	}

	// 3. Global sliding failure cap (25 failures / 5m across distinct IPs) blocks attempt 26.
	clk.Advance(loginRateLimitWindow + time.Second)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		PublicOrigin: strPtr("https://console.example.com"),
	}); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < loginRateLimitGlobalMaxFailures; i++ {
		b, _ := json.Marshal(map[string]string{"passcode": "wrong"})
		r := httptest.NewRequest(http.MethodPost, "http://console.example.com/_colabone_web/login", bytes.NewReader(b))
		r.Host = "console.example.com"
		r.RemoteAddr = "127.0.0.1:54321"
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		r.Header.Set("CF-Connecting-IP", fmt.Sprintf("198.51.100.%d", i+1))
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusUnauthorized {
			t.Fatalf("global failure %d expected 401, got %d", i+1, w.Code)
		}
	}
	{
		b, _ := json.Marshal(map[string]string{"passcode": passcode})
		r := httptest.NewRequest(http.MethodPost, "http://console.example.com/_colabone_web/login", bytes.NewReader(b))
		r.Host = "console.example.com"
		r.RemoteAddr = "127.0.0.1:54321"
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		r.Header.Set("CF-Connecting-IP", "198.51.100.250")
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusTooManyRequests {
			t.Fatalf("expected 429 after %d global failures across rotating IPs, got %d", loginRateLimitGlobalMaxFailures, w.Code)
		}
	}

	// 4. Concurrent login burst from the same IP is atomic: at most loginRateLimitMaxFailures get 401.
	clk.Advance(loginRateLimitWindow + time.Second)
	const burst = 16
	codes := make(chan int, burst)
	var wg sync.WaitGroup
	for i := 0; i < burst; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			b, _ := json.Marshal(map[string]string{"passcode": "wrong-concurrent"})
			r := httptest.NewRequest(http.MethodPost, "http://console.example.com/_colabone_web/login", bytes.NewReader(b))
			r.Host = "console.example.com"
			r.RemoteAddr = "127.0.0.1:54321"
			r.Header.Set(ClientHeaderName, ClientHeaderValue)
			r.Header.Set("CF-Connecting-IP", "203.0.113.77")
			w := httptest.NewRecorder()
			wc.Handler().ServeHTTP(w, r)
			codes <- w.Code
		}()
	}
	wg.Wait()
	close(codes)
	unauthCount, limitCount := 0, 0
	for code := range codes {
		switch code {
		case http.StatusUnauthorized:
			unauthCount++
		case http.StatusTooManyRequests:
			limitCount++
		default:
			t.Fatalf("unexpected concurrent login status %d", code)
		}
	}
	if unauthCount != loginRateLimitMaxFailures || limitCount != burst-loginRateLimitMaxFailures {
		t.Fatalf("atomic rate limit broken: 401=%d 429=%d (want %d and %d)", unauthCount, limitCount, loginRateLimitMaxFailures, burst-loginRateLimitMaxFailures)
	}

	// 5. In BindModeLAN WITH PublicOrigin configured, untrusted LAN peers (e.g. 192.168.50.99)
	// MUST NOT spoof CF-Connecting-IP, X-Forwarded-Proto, or CF-Visitor even with matching Host.
	clk.Advance(loginRateLimitWindow + time.Second)
	for i := 0; i < loginRateLimitMaxFailures; i++ {
		b, _ := json.Marshal(map[string]string{"passcode": "wrong-lan"})
		r := httptest.NewRequest(http.MethodPost, "http://console.example.com/_colabone_web/login", bytes.NewReader(b))
		r.Host = "console.example.com"
		r.RemoteAddr = "192.168.50.99:4444"
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		r.Header.Set("CF-Connecting-IP", fmt.Sprintf("203.0.113.%d", i+50))
		r.Header.Set("X-Forwarded-Proto", "https")
		r.Header.Set("CF-Visitor", `{"scheme":"https"}`)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusUnauthorized {
			t.Fatalf("LAN spoof attempt %d expected 401, got %d", i+1, w.Code)
		}
	}
	{
		b, _ := json.Marshal(map[string]string{"passcode": passcode})
		r := httptest.NewRequest(http.MethodPost, "http://console.example.com/_colabone_web/login", bytes.NewReader(b))
		r.Host = "console.example.com"
		r.RemoteAddr = "192.168.50.99:4444"
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		r.Header.Set("CF-Connecting-IP", "203.0.113.249")
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusTooManyRequests {
			t.Fatalf("expected untrusted LAN peer in BindModeLAN to be rate-limited despite rotating CF-Connecting-IP, got %d", w.Code)
		}
	}
	{
		r := httptest.NewRequest(http.MethodGet, "http://console.example.com/", nil)
		r.Host = "console.example.com"
		r.RemoteAddr = "192.168.50.99:4444"
		r.Header.Set("X-Forwarded-Proto", "https")
		r.Header.Set("CF-Visitor", `{"scheme":"https"}`)
		if wc.isHTTPSRequest(r) {
			t.Fatal("untrusted LAN peer in BindModeLAN must not forge HTTPS via X-Forwarded-Proto or CF-Visitor")
		}
	}
	// Mismatched Host on loopback ignores CF-Connecting-IP and CF-Visitor even when PublicOrigin is set.
	{
		r := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/", nil)
		r.Host = "127.0.0.1:3232"
		r.RemoteAddr = "127.0.0.1:54321"
		r.Header.Set("CF-Connecting-IP", "203.0.113.9")
		r.Header.Set("CF-Visitor", `{"scheme":"https"}`)
		if info := wc.resolveClientIPInfo(r); info.IP != "127.0.0.1" || info.Source != "remote-addr" {
			t.Fatalf("mismatched Host must ignore CF-Connecting-IP, got %+v", info)
		}
		if wc.isHTTPSRequest(r) {
			t.Fatal("mismatched Host must ignore CF-Visitor")
		}
	}
}

func TestCommandBodyLimitsAndMediaUploadExemption(t *testing.T) {
	if maxCommandBodyBytes != 64<<20 {
		t.Fatalf("maxCommandBodyBytes = %d, want 64 MiB", maxCommandBodyBytes)
	}
	if maxMediaUploadCommandBodyBytes != 240<<20 {
		t.Fatalf("maxMediaUploadCommandBodyBytes = %d, want 240 MiB", maxMediaUploadCommandBodyBytes)
	}

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
			return fmt.Sprintf(`{"action":%q}`, method), nil
		},
	})
	defer wc.Close()

	// Use compact limits for fast, deterministic boundary checks while preserving exact production logic.
	wc.maxCommandBodyBytes = 8 << 10             // 8 KiB normal limit
	wc.maxMediaUploadCommandBodyBytes = 32 << 10 // 32 KiB media upload limit

	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	postCmd := func(rawBody string, chunked bool) *httptest.ResponseRecorder {
		var body io.Reader = strings.NewReader(rawBody)
		if chunked {
			body = io.NopCloser(strings.NewReader(rawBody))
		}
		r := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:3232/api/command", body)
		if chunked {
			r.ContentLength = -1
		}
		r.RemoteAddr = "127.0.0.1:54321"
		r.AddCookie(cookie)
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}

	// Normal command exceeding normal limit -> 413 (both Content-Length and chunked).
	normalTooLarge := `{"action":"models.list","payload":{"blob":"` + strings.Repeat("a", 12<<10) + `"}}`
	if w := postCmd(normalTooLarge, false); w.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("normal command > limit (Content-Length) expected 413, got %d", w.Code)
	}
	if w := postCmd(normalTooLarge, true); w.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("normal command > limit (chunked) expected 413, got %d", w.Code)
	}

	// Image-bearing fashion commands use the same bounded media upload allowance.
	for _, action := range []string{
		"comfyui.input.upload",
		"comfyui.draft.media.save",
		"comfyui.live.avatars.clip.upload",
		"comfyui.live.driving.upload",
		"fashion.models.save",
		"fashion.model.generate_views",
		"fashion.tryon.run_api",
		"anime.cast.save",
		"anime.cast.generate_views",
		"anime.projects.save",
		"anime.keyframe.generate",
		"anime.keyframe.edit",
	} {
		mediaOK := fmt.Sprintf(`{"action":%q,"payload":{"data":%q}}`, action, strings.Repeat("b", 20<<10))
		if w := postCmd(mediaOK, false); w.Code != http.StatusOK {
			t.Fatalf("media upload %q expected 200, got %d body=%s", action, w.Code, w.Body.String())
		}
		if w := postCmd(mediaOK, true); w.Code != http.StatusOK {
			t.Fatalf("chunked media upload %q expected 200, got %d body=%s", action, w.Code, w.Body.String())
		}
	}

	// Media upload exceeding mediaLimit -> 413.
	mediaTooLarge := `{"action":"comfyui.input.upload","payload":{"data":"` + strings.Repeat("c", 36<<10) + `"}}`
	if w := postCmd(mediaTooLarge, true); w.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("media upload > mediaLimit expected 413, got %d", w.Code)
	}

	// Duplicate-action JSON bypass attempt: leading media action followed by non-media action -> 413!
	dupBypass := `{"action":"comfyui.input.upload","payload":{"blob":"` + strings.Repeat("d", 16<<10) + `"},"action":"models.list"}`
	if w := postCmd(dupBypass, true); w.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("duplicate-action body limit bypass expected 413, got %d body=%s", w.Code, w.Body.String())
	}
}

func TestWebConsolePostCloseOperationsAndCallbackSuppression(t *testing.T) {
	var closedFlag bool
	var callbackMu sync.Mutex
	callbacksAfterClose := 0

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		OnStateChange: func(ColabOneWebConsoleState) {
			callbackMu.Lock()
			if closedFlag {
				callbacksAfterClose++
			}
			callbackMu.Unlock()
		},
	})

	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	}); err != nil {
		t.Fatalf("Update enable failed: %v", err)
	}

	callbackMu.Lock()
	closedFlag = true
	callbackMu.Unlock()
	wc.Close()

	if err := wc.StartIfEnabled(); err != nil {
		t.Fatalf("StartIfEnabled after Close expected nil no-op, got %v", err)
	}
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(true)}); err == nil {
		t.Fatal("expected Update after Close to return error")
	}
	if _, err := wc.SetPasscode("new-passcode-123"); err == nil {
		t.Fatal("expected SetPasscode after Close to return error")
	}
	if _, err := wc.CreateLoginTicket(false); err == nil {
		t.Fatal("expected CreateLoginTicket after Close to return error")
	}
	_ = wc.RevokeSessions()
	wc.emitStateChange(wc.State())

	callbackMu.Lock()
	gotAfter := callbacksAfterClose
	callbackMu.Unlock()
	if gotAfter != 0 {
		t.Fatalf("expected 0 OnStateChange callbacks after Close(), got %d", gotAfter)
	}
}

func TestWebConsoleBrandLogoAndFaviconRoutes(t *testing.T) {
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir:  t.TempDir(),
		Vault:      newMemoryVault(),
		FrontendFS: sampleFrontendFS,
	})
	defer wc.Close()

	// 1. Login page embeds the real ColabOne software logo for both favicon and brand logo.
	loginReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232/_colabone_web/login", nil)
	loginRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(loginRec, loginReq)
	if loginRec.Code != http.StatusOK {
		t.Fatalf("login page expected 200, got %d", loginRec.Code)
	}
	body := loginRec.Body.String()
	wantURI := brandicon.DataURI()
	if !strings.Contains(body, `<link rel="icon" type="image/svg+xml" href="`+wantURI+`">`) {
		t.Fatalf("login page favicon link does not embed ColabOne brandicon data URI")
	}
	if !strings.Contains(body, `<img class="co-brand-logo" src="`+wantURI+`" alt="ColabOne" width="32" height="32">`) {
		t.Fatalf("login page brand logo img does not embed ColabOne brandicon data URI")
	}
	if !strings.Contains(body, `<link rel="alternate icon" type="image/x-icon" href="/favicon.ico">`) {
		t.Fatalf("login page missing /favicon.ico alternate icon link")
	}
	if !strings.Contains(body, `<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">`) {
		t.Fatalf("login page missing /apple-touch-icon.png link")
	}
	if strings.Contains(body, brandicon.FallbackDataURI()) {
		t.Fatalf("login page must not render the placeholder fallback icon")
	}
	if csp := loginRec.Header().Get("Content-Security-Policy"); !strings.Contains(csp, "img-src 'self' data:;") {
		t.Fatalf("login page CSP missing img-src 'self' data:; got %q", csp)
	}

	// Verify decoded data URI matches the trimmed ColabOne portrait SVG.
	decoded, err := base64.StdEncoding.DecodeString(strings.TrimPrefix(wantURI, "data:image/svg+xml;base64,"))
	if err != nil {
		t.Fatalf("decode brandicon data URI: %v", err)
	}
	if !strings.Contains(string(decoded), "<title>ColabOne</title>") || !strings.Contains(string(decoded), `viewBox="120 120 1014 1014"`) {
		t.Fatalf("decoded login page icon does not look like trimmed ColabOne icon.svg")
	}

	// 2. Public favicon/icon routes work for GET and HEAD before login and match embedded assets.
	assetCases := []struct {
		path        string
		contentType string
		wantBytes   []byte
	}{
		{"/favicon.ico", "image/x-icon", brandicon.FaviconICOBytes()},
		{"/apple-touch-icon.png", "image/png", brandicon.AppleTouchIconPNGBytes()},
		{"/apple-touch-icon-precomposed.png", "image/png", brandicon.AppleTouchIconPNGBytes()},
		{"/_colabone_web/icon.svg", "image/svg+xml", brandicon.SVGBytes()},
	}
	for _, tc := range assetCases {
		getReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232"+tc.path, nil)
		getRec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(getRec, getReq)
		if getRec.Code != http.StatusOK {
			t.Fatalf("GET %s expected 200, got %d", tc.path, getRec.Code)
		}
		if gotCT := getRec.Header().Get("Content-Type"); gotCT != tc.contentType {
			t.Fatalf("GET %s Content-Type = %q, want %q", tc.path, gotCT, tc.contentType)
		}
		if !bytes.Equal(getRec.Body.Bytes(), tc.wantBytes) {
			t.Fatalf("GET %s bytes do not match embedded brandicon asset", tc.path)
		}

		headReq := httptest.NewRequest(http.MethodHead, "http://127.0.0.1:3232"+tc.path, nil)
		headRec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(headRec, headReq)
		if headRec.Code != http.StatusOK || headRec.Body.Len() != 0 {
			t.Fatalf("HEAD %s expected 200 empty body, got %d len=%d", tc.path, headRec.Code, headRec.Body.Len())
		}

		postReq := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:3232"+tc.path, nil)
		postRec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(postRec, postReq)
		if postRec.Code != http.StatusMethodNotAllowed {
			t.Fatalf("POST %s expected 405, got %d", tc.path, postRec.Code)
		}

		badHostReq := httptest.NewRequest(http.MethodGet, "http://127.0.0.1:3232"+tc.path, nil)
		badHostReq.Host = "evil.example.com"
		badHostRec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(badHostRec, badHostReq)
		if badHostRec.Code != http.StatusForbidden {
			t.Fatalf("disallowed Host on %s expected 403, got %d", tc.path, badHostRec.Code)
		}
	}
}

func TestLoginAndRedeemAtomicAgainstConcurrentRevocationAndStop(t *testing.T) {
	clk := newFakeClock(time.Date(2026, 11, 26, 12, 0, 0, 0, time.UTC))
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		Now:       clk.Now,
	})
	defer wc.Close()

	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	}); err != nil {
		t.Fatal(err)
	}
	initialPass, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}

	// Issue tickets and hammer login + redeem concurrently while rotating passcode & revoking sessions.
	var wg sync.WaitGroup
	for i := 0; i < 6; i++ {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			for j := 0; j < 10; j++ {
				b, _ := json.Marshal(map[string]string{"passcode": initialPass})
				req := httptest.NewRequest(http.MethodPost, "http://127.0.0.1/_colabone_web/login", bytes.NewReader(b))
				req.RemoteAddr = fmt.Sprintf("10.0.0.%d:1234", idx+1)
				req.Header.Set("Content-Type", "application/json")
				req.Header.Set(ClientHeaderName, ClientHeaderValue)
				rec := httptest.NewRecorder()
				wc.Handler().ServeHTTP(rec, req)
			}
		}(i)
	}
	wg.Add(1)
	go func() {
		defer wg.Done()
		for j := 0; j < 6; j++ {
			if tk, tkErr := wc.CreateLoginTicket(true); tkErr == nil {
				u, _ := url.Parse(tk.LocalURL)
				r := httptest.NewRequest(http.MethodGet, u.RequestURI(), nil)
				r.Host = u.Host
				wc.Handler().ServeHTTP(httptest.NewRecorder(), r)
			}
			wc.RevokeSessions()
		}
	}()
	wg.Add(1)
	go func() {
		defer wg.Done()
		_, _ = wc.SetPasscode("rotated-passcode-123456")
	}()
	wg.Wait()

	// After SetPasscode + RevokeSessions (and advancing past global rate-limit window), old passcode MUST never authenticate.
	wc.RevokeSessions()
	clk.Advance(loginRateLimitWindow + time.Second)
	b, _ := json.Marshal(map[string]string{"passcode": initialPass})
	req := httptest.NewRequest(http.MethodPost, "http://127.0.0.1/_colabone_web/login", bytes.NewReader(b))
	req.RemoteAddr = "10.0.0.99:1234"
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set(ClientHeaderName, ClientHeaderValue)
	rec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(rec, req)
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("old passcode expected 401 after rotation, got %d", rec.Code)
	}
	if wc.State().ActiveSessions != 0 {
		t.Fatalf("expected 0 active sessions after revoke + failed login, got %d", wc.State().ActiveSessions)
	}
}

func TestLiveStudioWSProxyHardening(t *testing.T) {
	// Mock upstream Live Studio WS server.
	var dropRawNext atomic.Bool
	upstream := httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter, r *http.Request) {
		if r.URL.Path != colabOneLiveWSUpstreamPath {
			http.NotFound(rw, r)
			return
		}
		conn, err := websocket.Accept(rw, r, &websocket.AcceptOptions{InsecureSkipVerify: true})
		if err != nil {
			return
		}
		if dropRawNext.Swap(false) {
			// Abruptly close TCP connection without sending a WS close frame.
			_ = conn.CloseNow()
			return
		}
		defer conn.CloseNow()
		for {
			mt, data, readErr := conn.Read(r.Context())
			if readErr != nil {
				return
			}
			if writeErr := conn.Write(r.Context(), mt, data); writeErr != nil {
				return
			}
		}
	}))
	defer upstream.Close()

	snapPayload, _ := json.Marshal(map[string]any{
		"runtime": map[string]any{
			"comfyui": map[string]any{
				"canvas": map[string]any{
					"url": upstream.URL,
				},
			},
		},
	})

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(ctx context.Context, method string, params map[string]any) (string, error) {
			if method == "snapshot" {
				return string(snapPayload), nil
			}
			return `{}`, nil
		},
	})
	wc.liveWSAllowLocal = true
	wc.liveWSHTTPClient = upstream.Client()
	defer wc.Close()

	port := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled: boolPtr(true),
		Port:    intPtr(port),
	}); err != nil {
		t.Fatal(err)
	}
	pass, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	proxySrv := httptest.NewServer(wc.Handler())
	defer proxySrv.Close()
	proxyURL, err := url.Parse(proxySrv.URL)
	if err != nil {
		t.Fatal(err)
	}

	// Authenticate via POST /_colabone_web/login to obtain a real session cookie.
	loginBody, _ := json.Marshal(map[string]string{"passcode": pass})
	loginReq, _ := http.NewRequest(http.MethodPost, proxySrv.URL+"/_colabone_web/login", bytes.NewReader(loginBody))
	loginReq.Header.Set("Content-Type", "application/json")
	loginReq.Header.Set("Origin", proxySrv.URL)
	loginReq.Header.Set(ClientHeaderName, ClientHeaderValue)
	loginResp, err := proxySrv.Client().Do(loginReq)
	if err != nil {
		t.Fatal(err)
	}
	defer loginResp.Body.Close()
	if loginResp.StatusCode != http.StatusOK {
		t.Fatalf("login failed with status %d", loginResp.StatusCode)
	}
	var sessionCookie *http.Cookie
	for _, c := range loginResp.Cookies() {
		if c.Name == SessionCookieName {
			sessionCookie = c
			break
		}
	}
	if sessionCookie == nil {
		t.Fatal("missing session cookie after login")
	}

	// 1. Missing Origin -> 403.
	noOriginReq, _ := http.NewRequest(http.MethodGet, proxySrv.URL+colabOneLiveWSProxyPath, nil)
	noOriginReq.AddCookie(sessionCookie)
	noOriginResp, err := proxySrv.Client().Do(noOriginReq)
	if err != nil {
		t.Fatal(err)
	}
	noOriginResp.Body.Close()
	if noOriginResp.StatusCode != http.StatusForbidden {
		t.Fatalf("missing Origin expected 403, got %d", noOriginResp.StatusCode)
	}

	// 2. Valid Origin but missing WebSocket upgrade headers -> 400 (before dialing upstream).
	badUpgradeReq, _ := http.NewRequest(http.MethodGet, proxySrv.URL+colabOneLiveWSProxyPath, nil)
	badUpgradeReq.AddCookie(sessionCookie)
	badUpgradeReq.Header.Set("Origin", proxySrv.URL)
	badUpgradeResp, err := proxySrv.Client().Do(badUpgradeReq)
	if err != nil {
		t.Fatal(err)
	}
	badUpgradeResp.Body.Close()
	if badUpgradeResp.StatusCode != http.StatusBadRequest {
		t.Fatalf("non-WS upgrade expected 400, got %d", badUpgradeResp.StatusCode)
	}

	wsURL := "ws://" + proxyURL.Host + colabOneLiveWSProxyPath
	dialHeaders := http.Header{
		"Origin": {proxySrv.URL},
		"Cookie": {sessionCookie.Name + "=" + sessionCookie.Value},
	}

	// 3. Upstream abnormal drop without close frame forwards 1014 (StatusBadGateway) instead of 1000.
	dropRawNext.Store(true)
	ctxDrop, cancelDrop := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancelDrop()
	dropConn, _, err := websocket.Dial(ctxDrop, wsURL, &websocket.DialOptions{
		HTTPClient: proxySrv.Client(),
		HTTPHeader: dialHeaders,
	})
	if err != nil {
		t.Fatalf("dial for upstream-drop test failed: %v", err)
	}
	_, _, readErr := dropConn.Read(ctxDrop)
	_ = dropConn.CloseNow()
	if gotCode := websocket.CloseStatus(readErr); gotCode != websocket.StatusBadGateway {
		t.Fatalf("upstream abrupt drop close status = %v, want %v (1014), err=%v", gotCode, websocket.StatusBadGateway, readErr)
	}

	// 4. Concurrency cap rejects (colabOneLiveWSMaxConcurrent + 1)-th connection with 429 + Retry-After,
	// and RevokeSessions tears down all active proxied WebSockets immediately with 4401.
	ctxPool, cancelPool := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancelPool()
	conns := make([]*websocket.Conn, 0, colabOneLiveWSMaxConcurrent)
	for i := 0; i < colabOneLiveWSMaxConcurrent; i++ {
		c, _, dialErr := websocket.Dial(ctxPool, wsURL, &websocket.DialOptions{
			HTTPClient: proxySrv.Client(),
			HTTPHeader: dialHeaders,
		})
		if dialErr != nil {
			t.Fatalf("dial %d failed: %v", i, dialErr)
		}
		conns = append(conns, c)
	}
	defer func() {
		for _, c := range conns {
			_ = c.CloseNow()
		}
	}()

	_, overflowResp, overflowErr := websocket.Dial(ctxPool, wsURL, &websocket.DialOptions{
		HTTPClient: proxySrv.Client(),
		HTTPHeader: dialHeaders,
	})
	if overflowErr == nil || overflowResp == nil || overflowResp.StatusCode != http.StatusTooManyRequests {
		status := 0
		if overflowResp != nil {
			status = overflowResp.StatusCode
		}
		t.Fatalf("expected 429 on concurrency overflow, got status=%d err=%v", status, overflowErr)
	}
	if strings.TrimSpace(overflowResp.Header.Get("Retry-After")) == "" {
		t.Fatalf("expected Retry-After header on 429 overflow")
	}

	// RevokeSessions must immediately terminate active live WS proxy connections with 4401.
	wc.RevokeSessions()
	for i, c := range conns {
		readCtx, cancelRead := context.WithTimeout(context.Background(), 3*time.Second)
		_, _, rErr := c.Read(readCtx)
		cancelRead()
		if gotCode := websocket.CloseStatus(rErr); gotCode != websocket.StatusCode(4401) {
			t.Fatalf("conn %d after RevokeSessions close status = %v, want 4401 (err=%v)", i, gotCode, rErr)
		}
	}
}

func TestWebSettingsSaveBlocksHostSecretsAndAllowsSafeFields(t *testing.T) {
	var calls []map[string]any
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
			if method == "settings.save" {
				calls = append(calls, payload)
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)

	postCmd := func(body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:3232/api/command", strings.NewReader(body))
		r.Host = "127.0.0.1:3232"
		r.AddCookie(cookie)
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}

	for _, forbidden := range []string{
		`{"action":"settings.save","payload":{"assign_proxy":"http://127.0.0.1:8080"}}`,
		`{"action":"settings.save","payload":{"clear_assign_proxy":true}}`,
		`{"action":"settings.save","payload":{"hf_token":"hf_secret_123"}}`,
		`{"action":"settings.save","payload":{"Assign_Proxy":"http://169.254.169.254:80"}}`,
		`{"action":"settings.save","payload":{"gpu":"T4","assign_proxy":"socks5://10.0.0.1:1080"}}`,
		`{"action":"settings.save","payload":{"unknown_key":123}}`,
		`{"action":"settings.save","payload":{"comfy_show_studio_tab":"true"}}`,
		`{"action":"settings.save","payload":{"comfy_show_live_tab":1}}`,
		`{"action":"settings.save","payload":{"comfy_show_builtin_workflows":"false"}}`,
		`{"action":"settings.save","payload":{"auto_start_public_api":"true"}}`,
	} {
		w := postCmd(forbidden)
		if w.Code != http.StatusForbidden {
			t.Fatalf("settings.save %s expected 403, got %d body=%q", forbidden, w.Code, w.Body.String())
		}
		var errBody map[string]string
		if err := json.Unmarshal(w.Body.Bytes(), &errBody); err != nil || errBody["error"] != errWebSettingsSaveSecretRestricted {
			t.Fatalf("settings.save %s expected %q, got %q", forbidden, errWebSettingsSaveSecretRestricted, w.Body.String())
		}
	}
	if len(calls) != 0 {
		t.Fatalf("blocked settings.save payloads must never reach CallBridge, got %+v", calls)
	}

	safe := `{"action":"settings.save","payload":{"gpu":"L4","idle_minutes":45,"assign_proxy_enabled":false,"download_threads":8,"assign_retry_interval_seconds":15,"auto_drive":true,"auto_start_public_api":false,"comfy_show_studio_tab":true,"comfy_show_live_tab":false,"comfy_show_builtin_workflows":true}}`
	w := postCmd(safe)
	if w.Code != http.StatusOK {
		t.Fatalf("safe settings.save expected 200, got %d body=%q", w.Code, w.Body.String())
	}
	if len(calls) != 1 ||
		calls[0]["gpu"] != "L4" ||
		calls[0]["assign_proxy_enabled"] != false ||
		calls[0]["assign_retry_interval_seconds"] != float64(15) ||
		calls[0]["auto_start_public_api"] != false ||
		calls[0]["comfy_show_studio_tab"] != true ||
		calls[0]["comfy_show_live_tab"] != false ||
		calls[0]["comfy_show_builtin_workflows"] != true {
		t.Fatalf("expected sanitized safe settings.save forwarded, got %+v", calls)
	}
}

type stubNetListener struct {
	addr   net.Addr
	closed chan struct{}
	once   sync.Once
}

func newStubNetListener(addr net.Addr) *stubNetListener {
	return &stubNetListener{
		addr:   addr,
		closed: make(chan struct{}),
	}
}

func (l *stubNetListener) Accept() (net.Conn, error) {
	<-l.closed
	return nil, net.ErrClosed
}

func (l *stubNetListener) Close() error {
	l.once.Do(func() { close(l.closed) })
	return nil
}

func (l *stubNetListener) Addr() net.Addr {
	return l.addr
}

func TestListenTCPWithBindModesAndFallbacks(t *testing.T) {
	t.Run("LAN dual-stack wildcard bind", func(t *testing.T) {
		var calls []recordedListenCall
		ln := newStubNetListener(&net.TCPAddr{IP: net.IPv6zero, Port: 3232})
		listeners, addr, err := listenTCPWith(func(network, address string) (net.Listener, error) {
			calls = append(calls, recordedListenCall{network: network, address: address})
			return ln, nil
		}, BindModeLAN, 3232)
		if err != nil {
			t.Fatalf("listenTCPWith LAN failed: %v", err)
		}
		defer closeListeners(listeners)
		if addr != "0.0.0.0:3232" || len(listeners) != 1 || listeners[0] != ln {
			t.Fatalf("unexpected LAN result: addr=%q listeners=%v", addr, listeners)
		}
		if len(calls) != 1 || calls[0] != (recordedListenCall{network: "tcp", address: ":3232"}) {
			t.Fatalf("unexpected LAN listen calls: %+v", calls)
		}
	})

	t.Run("LAN falls back to tcp4 when dual-stack unavailable", func(t *testing.T) {
		var calls []recordedListenCall
		ln4 := newStubNetListener(&net.TCPAddr{IP: net.IPv4zero, Port: 3232})
		listeners, addr, err := listenTCPWith(func(network, address string) (net.Listener, error) {
			calls = append(calls, recordedListenCall{network: network, address: address})
			if network == "tcp" {
				return nil, errors.New("address family not supported by protocol")
			}
			return ln4, nil
		}, BindModeLAN, 3232)
		if err != nil {
			t.Fatalf("listenTCPWith LAN fallback failed: %v", err)
		}
		defer closeListeners(listeners)
		if addr != "0.0.0.0:3232" || len(listeners) != 1 || listeners[0] != ln4 {
			t.Fatalf("unexpected LAN fallback result: addr=%q listeners=%v", addr, listeners)
		}
		want := []recordedListenCall{
			{network: "tcp", address: ":3232"},
			{network: "tcp4", address: "0.0.0.0:3232"},
		}
		if len(calls) != len(want) || calls[0] != want[0] || calls[1] != want[1] {
			t.Fatalf("unexpected LAN fallback calls: got %+v want %+v", calls, want)
		}
	})

	t.Run("LAN addr-in-use does not fall back to tcp4", func(t *testing.T) {
		for _, tc := range []struct {
			name string
			err  error
		}{
			{name: "posix", err: syscall.EADDRINUSE},
			{name: "windows", err: errors.New("listen tcp :3232: bind: Only one usage of each socket address (protocol/network address/port) is normally permitted.")},
		} {
			t.Run(tc.name, func(t *testing.T) {
				var calls []recordedListenCall
				_, _, err := listenTCPWith(func(network, address string) (net.Listener, error) {
					calls = append(calls, recordedListenCall{network: network, address: address})
					return nil, tc.err
				}, BindModeLAN, 3232)
				if err == nil || !strings.Contains(err.Error(), "端口已被占用") {
					t.Fatalf("expected occupied-port error, got %v", err)
				}
				if len(calls) != 1 || calls[0] != (recordedListenCall{network: "tcp", address: ":3232"}) {
					t.Fatalf("expected single listen attempt on addr-in-use, got %+v", calls)
				}
			})
		}
	})

	t.Run("loopback binds tcp4 and best-effort tcp6", func(t *testing.T) {
		var calls []recordedListenCall
		ln4 := newStubNetListener(&net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 3232})
		ln6 := newStubNetListener(&net.TCPAddr{IP: net.IPv6loopback, Port: 3232})
		listeners, addr, err := listenTCPWith(func(network, address string) (net.Listener, error) {
			calls = append(calls, recordedListenCall{network: network, address: address})
			if network == "tcp4" {
				return ln4, nil
			}
			return ln6, nil
		}, BindModeLoopback, 3232)
		if err != nil {
			t.Fatalf("listenTCPWith loopback failed: %v", err)
		}
		defer closeListeners(listeners)
		if addr != "127.0.0.1:3232" || len(listeners) != 2 || listeners[0] != ln4 || listeners[1] != ln6 {
			t.Fatalf("unexpected loopback result: addr=%q listeners=%v", addr, listeners)
		}
		want := []recordedListenCall{
			{network: "tcp4", address: "127.0.0.1:3232"},
			{network: "tcp6", address: "[::1]:3232"},
		}
		if len(calls) != len(want) || calls[0] != want[0] || calls[1] != want[1] {
			t.Fatalf("unexpected loopback calls: got %+v want %+v", calls, want)
		}
	})

	t.Run("loopback succeeds when tcp6 unavailable", func(t *testing.T) {
		ln4 := newStubNetListener(&net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 3232})
		listeners, addr, err := listenTCPWith(func(network, address string) (net.Listener, error) {
			if network == "tcp6" {
				return nil, errors.New("ipv6 disabled")
			}
			return ln4, nil
		}, BindModeLoopback, 3232)
		if err != nil {
			t.Fatalf("listenTCPWith loopback without ipv6 failed: %v", err)
		}
		defer closeListeners(listeners)
		if addr != "127.0.0.1:3232" || len(listeners) != 1 || listeners[0] != ln4 {
			t.Fatalf("unexpected loopback ipv4-only result: addr=%q listeners=%v", addr, listeners)
		}
	})

	t.Run("test guard blocks uninjected non-loopback binds", func(t *testing.T) {
		for _, addr := range []string{":3232", "0.0.0.0:3232", "[::]:3232", "192.168.1.50:3232"} {
			ln, err := defaultNetListen("tcp", addr)
			if ln != nil {
				_ = ln.Close()
			}
			if err == nil || !strings.Contains(err.Error(), "non-loopback bind") {
				t.Fatalf("expected TestMain guard to block %q, got err=%v", addr, err)
			}
		}
	})
}

func TestLiveWSSSRFPrefixesOriginPinningAndUpdateTeardown(t *testing.T) {
	// 1. isPublicLiveWSAddr blocks all IANA non-global prefixes and accepts public IPs.
	for _, blocked := range []string{
		"0.0.0.1",
		"127.0.0.1",
		"10.0.0.1",
		"100.64.0.1",
		"169.254.169.254",
		"192.0.0.1",
		"192.0.2.1",
		"192.168.1.1",
		"198.18.0.1",
		"198.51.100.1",
		"203.0.113.1",
		"240.0.0.1",
		"::1",
		"64:ff9b::127.0.0.1",
		"64:ff9b:1::1",
		"2002:7f00:1::1",
		"2001::1",
		"2001:10::1",
		"2001:20::1",
		"2001:db8::1",
		"fec0::1",
		"::ffff:0:127.0.0.1",
		"fe80::1%eth0",
	} {
		addr := netip.MustParseAddr(blocked)
		if isPublicLiveWSAddr(addr) {
			t.Fatalf("expected %s to be rejected by isPublicLiveWSAddr", blocked)
		}
	}
	for _, allowed := range []string{"1.1.1.1", "8.8.8.8", "2606:4700:4700::1111"} {
		addr := netip.MustParseAddr(allowed)
		if !isPublicLiveWSAddr(addr) {
			t.Fatalf("expected public IP %s to be accepted by isPublicLiveWSAddr", allowed)
		}
	}

	// 2. resolveLiveStudioCanvasOrigin fails closed when comfy_canvas_settings.domain is empty or mismatched.
	var snapJSON string
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return snapJSON, nil
			}
			return `{}`, nil
		},
	})
	defer wc.Close()

	snapJSON = `{"runtime":{"comfyui":{"canvas":{"url":"https://canvas.example.com"}}}}`
	if _, err := wc.resolveLiveStudioCanvasOrigin(context.Background()); err == nil {
		t.Fatal("expected fail-closed error when comfy_canvas_settings.domain is missing")
	}
	snapJSON = `{"runtime":{"comfyui":{"canvas":{"url":"https://canvas.example.com"}}},"comfy_canvas_settings":{"domain":""}}`
	if _, err := wc.resolveLiveStudioCanvasOrigin(context.Background()); err == nil {
		t.Fatal("expected fail-closed error when comfy_canvas_settings.domain is empty")
	}
	snapJSON = `{"runtime":{"comfyui":{"canvas":{"url":"https://evil.example.com"}}},"comfy_canvas_settings":{"domain":"https://canvas.example.com"}}`
	if _, err := wc.resolveLiveStudioCanvasOrigin(context.Background()); err == nil {
		t.Fatal("expected error when canvas URL does not match pinned domain")
	}
	snapJSON = `{"runtime":{"comfyui":{"canvas":{"url":"https://canvas.example.com"}}},"comfy_canvas_settings":{"domain":"https://canvas.example.com"}}`
	gotOrigin, err := wc.resolveLiveStudioCanvasOrigin(context.Background())
	if err != nil || gotOrigin != "https://canvas.example.com" {
		t.Fatalf("expected pinned canvas origin, got %q err=%v", gotOrigin, err)
	}

	// 3. Port change (Case 4) and BindMode change (Case 5) cancel active Live WS connections with StatusGoingAway (1001).
	wc.listenFn = func(network, address string) (net.Listener, error) {
		return newStubNetListener(&net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 3232}), nil
	}
	p1 := reserveFreePort(t)
	p2 := reserveFreePort(t)
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(true), Port: intPtr(p1)}); err != nil {
		t.Fatalf("start webconsole: %v", err)
	}
	var gotReasonCase4, gotReasonCase5 websocket.StatusCode
	wc.mu.Lock()
	wc.liveWSConns[1] = colabOneLiveWSConn{cancel: func(code websocket.StatusCode) { gotReasonCase4 = code }}
	wc.mu.Unlock()
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Port: intPtr(p2)}); err != nil {
		t.Fatalf("port change failed: %v", err)
	}
	if gotReasonCase4 != websocket.StatusGoingAway {
		t.Fatalf("port change expected cancelAllLiveWSConns(1001), got %v", gotReasonCase4)
	}

	wc.mu.Lock()
	wc.liveWSConns[2] = colabOneLiveWSConn{cancel: func(code websocket.StatusCode) { gotReasonCase5 = code }}
	wc.mu.Unlock()
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{BindMode: strPtr(BindModeLAN)}); err != nil {
		t.Fatalf("bind mode change failed: %v", err)
	}
	if gotReasonCase5 != websocket.StatusGoingAway {
		t.Fatalf("bind mode change expected cancelAllLiveWSConns(1001), got %v", gotReasonCase5)
	}
}

func TestLoginPagePasswordToggleIconStateReflecting(t *testing.T) {
	page := renderColabOneWebLoginPage("en-US", "", "testnonce")
	wantShow := `<span class="co-icon-show">` + colabOneWebEyeOffSVG + `</span>`
	wantHide := `<span class="co-icon-hide">` + colabOneWebEyeSVG + `</span>`
	if !strings.Contains(page, wantShow) || !strings.Contains(page, wantHide) {
		t.Fatalf("login page eye toggle must render slashed-eye when masked (.co-icon-show) and open-eye when revealed (.co-icon-hide)")
	}
}
