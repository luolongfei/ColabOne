package webconsole

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/fsutil"
)

const (
	// WorkflowShareAuditLogsFilename is the JSON file persisted in ConfigDir holding per-share operation logs.
	WorkflowShareAuditLogsFilename = "workflow-share-logs.json"

	workflowShareOnlineWindow            = 10 * time.Second
	workflowShareActiveOnlineWindow      = 8 * time.Second
	workflowShareBackgroundOnlineWindow  = 25 * time.Second
	maxWorkflowShareTabsPerSession       = 12
	maxWorkflowSharePresenceBodyBytes    = 2048
	maxWorkflowShareTabIDRunes           = 48
	maxWorkflowShareActivityRunes        = 80
	maxWorkflowShareWorkflowIDRunes      = 80
	maxWorkflowShareAuditEntriesPerShare = 500
	maxWorkflowShareBlockedIPs           = 256
	workflowShareBlockedLogCooldown      = 30 * time.Second
	workflowShareAuditLogsVersion        = 1
	maxWorkflowShareUserAgentRunes       = 256
	maxWorkflowShareBlockReasonRunes     = 120
	maxWorkflowShareAuditSummaryRunes    = 240
	maxWorkflowShareAuditDetailRunes     = 320

	sharePresenceActive     = "active"
	sharePresenceIdle       = "idle"
	sharePresenceBackground = "background"
	sharePresenceOffline    = "offline"
)

var cgnatProxyPrefix = netip.MustParsePrefix("100.64.0.0/10")

// ColabOneWorkflowShareBlockedIP records an IP blocked from accessing a specific workflow share.
type ColabOneWorkflowShareBlockedIP struct {
	IP        string `json:"ip"`
	BlockedAt int64  `json:"blocked_at"`
	Reason    string `json:"reason,omitempty"`
	Country   string `json:"country,omitempty"`
}

// ColabOneWorkflowShareSessionView exposes a sanitized live/recent visitor session
// for the host Share Detail View.
type ColabOneWorkflowShareSessionView struct {
	SessionID           string `json:"session_id"`
	ClientIP            string `json:"client_ip"`
	IPSource            string `json:"ip_source,omitempty"`
	Country             string `json:"country,omitempty"`
	Device              string `json:"device,omitempty"`
	UserAgent           string `json:"user_agent,omitempty"`
	Online              bool   `json:"online"`
	PresenceState       string `json:"presence_state,omitempty"` // "active" | "idle" | "background" | "offline"
	PageVisible         bool   `json:"page_visible,omitempty"`
	PageFocused         bool   `json:"page_focused,omitempty"`
	CurrentActivity     string `json:"current_activity,omitempty"`
	CurrentActivityKind string `json:"current_activity_kind,omitempty"`
	CurrentWorkflowID   string `json:"current_workflow_id,omitempty"`
	PresenceSince       int64  `json:"presence_since,omitempty"`
	TabCount            int    `json:"tab_count,omitempty"`
	CreatedAt           int64  `json:"created_at"`
	LastSeen            int64  `json:"last_seen"`
	LastAction          string `json:"last_action,omitempty"`
	LastActionAt        int64  `json:"last_action_at,omitempty"`
	ActiveTasks         int    `json:"active_tasks,omitempty"`
}

type colabOneShareTabPresence struct {
	State          string
	Visible        bool
	Focused        bool
	Activity       string
	ActivityKind   string
	WorkflowID     string
	UpdatedAt      time.Time
	StateChangedAt time.Time
	LastActiveAt   time.Time
}

type colabOneResolvedSharePresence struct {
	Online         bool
	State          string // "active" | "idle" | "background" | "offline"
	Visible        bool
	Focused        bool
	Activity       string
	ActivityKind   string
	WorkflowID     string
	StateChangedAt time.Time
	TabCount       int
}

type colabOneSharePresenceRequest struct {
	TabID        string `json:"tab_id"`
	State        string `json:"state"`
	Visible      *bool  `json:"visible,omitempty"`
	Focused      *bool  `json:"focused,omitempty"`
	ActivityKind string `json:"activity_kind,omitempty"`
	WorkflowID   string `json:"workflow_id,omitempty"`
	Activity     string `json:"activity,omitempty"`
}

// ColabOneWorkflowShareAuditEntry records one persisted guest or admin action for a workflow share.
type ColabOneWorkflowShareAuditEntry struct {
	ID         string `json:"id"`
	Timestamp  int64  `json:"timestamp"`
	Actor      string `json:"actor"`    // "guest" | "admin" | "system"
	Category   string `json:"category"` // "access" | "workflow" | "gpu" | "output" | "ai" | "governance"
	Action     string `json:"action"`
	Outcome    string `json:"outcome"` // "ok" | "blocked" | "error"
	SessionID  string `json:"session_id,omitempty"`
	ClientIP   string `json:"client_ip,omitempty"`
	IPSource   string `json:"ip_source,omitempty"`
	Country    string `json:"country,omitempty"`
	Device     string `json:"device,omitempty"`
	Summary    string `json:"summary"`
	Detail     string `json:"detail,omitempty"`
	WorkflowID string `json:"workflow_id,omitempty"`
	TaskID     string `json:"task_id,omitempty"`
	OutputID   string `json:"output_id,omitempty"`
}

type colabOneWorkflowShareAuditLogsFile struct {
	Version int                                          `json:"version"`
	Logs    map[string][]ColabOneWorkflowShareAuditEntry `json:"logs"`
}

type colabOneClientIPInfo struct {
	IP       string
	Source   string // "cf-connecting-ip" | "true-client-ip" | "x-forwarded-for" | "remote-addr"
	Country  string // uppercase ISO-3166-1 alpha-2 from CF-IPCountry when trusted
	ViaProxy bool
	ProxyIP  string
}

func isTrustedProxyAddr(addr netip.Addr) bool {
	if !addr.IsValid() {
		return false
	}
	u := addr.Unmap()
	return u.IsLoopback() || u.IsPrivate() || u.IsLinkLocalUnicast() || cgnatProxyPrefix.Contains(u)
}

func isTrustedProxyRemoteAddr(r *http.Request) bool {
	addr, ok := remoteAddrIP(r)
	return ok && isTrustedProxyAddr(addr)
}

func parseRightmostHeaderIP(values []string) (netip.Addr, bool) {
	for i := len(values) - 1; i >= 0; i-- {
		parts := strings.Split(values[i], ",")
		for j := len(parts) - 1; j >= 0; j-- {
			cand := strings.TrimSpace(parts[j])
			if cand == "" {
				continue
			}
			parsed, err := netip.ParseAddr(cand)
			if err != nil || parsed.Zone() != "" {
				return netip.Addr{}, false
			}
			return parsed.Unmap(), true
		}
	}
	return netip.Addr{}, false
}

func parseXForwardedForClientIP(values []string) (netip.Addr, bool) {
	var all []netip.Addr
	for _, raw := range values {
		for _, part := range strings.Split(raw, ",") {
			cand := strings.TrimSpace(part)
			if cand == "" {
				continue
			}
			parsed, err := netip.ParseAddr(cand)
			if err != nil || parsed.Zone() != "" {
				continue
			}
			all = append(all, parsed.Unmap())
		}
	}
	if len(all) == 0 {
		return netip.Addr{}, false
	}
	// Walk right-to-left skipping trusted private/loopback proxy hops so client-prepended
	// spoofing entries cannot override the edge proxy's recorded client IP.
	for i := len(all) - 1; i >= 0; i-- {
		if !isTrustedProxyAddr(all[i]) {
			return all[i], true
		}
	}
	return all[0], true
}

func parseTrustedCFCountry(r *http.Request) string {
	if r == nil {
		return ""
	}
	vals := r.Header.Values("CF-IPCountry")
	for i := len(vals) - 1; i >= 0; i-- {
		code := strings.ToUpper(strings.TrimSpace(vals[i]))
		if len(code) != 2 || code == "XX" {
			continue
		}
		valid := true
		for k := 0; k < 2; k++ {
			c := code[k]
			if !((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) {
				valid = false
				break
			}
		}
		if valid {
			return code
		}
	}
	return ""
}

func resolveClientIPInfoWithTrust(r *http.Request, trustProxyHeaders bool) colabOneClientIPInfo {
	return resolveClientIPInfoWithPredicate(r, trustProxyHeaders, isTrustedProxyAddr)
}

func resolveClientIPInfoWithPredicate(r *http.Request, trustProxyHeaders bool, isImmediateTrusted func(netip.Addr) bool) colabOneClientIPInfo {
	if r == nil {
		return colabOneClientIPInfo{IP: "unknown", Source: "remote-addr"}
	}
	if addr, ok := remoteAddrIP(r); ok {
		remoteStr := addr.String()
		if trustProxyHeaders && isImmediateTrusted != nil && isImmediateTrusted(addr) {
			country := parseTrustedCFCountry(r)
			if cfVals := r.Header.Values("CF-Connecting-IP"); len(cfVals) > 0 {
				if parsed, valid := parseRightmostHeaderIP(cfVals); valid {
					return colabOneClientIPInfo{
						IP:       parsed.String(),
						Source:   "cf-connecting-ip",
						Country:  country,
						ViaProxy: true,
						ProxyIP:  remoteStr,
					}
				}
				return colabOneClientIPInfo{
					IP:     remoteStr,
					Source: "remote-addr",
				}
			}
			if tcVals := r.Header.Values("True-Client-IP"); len(tcVals) > 0 {
				if parsed, valid := parseRightmostHeaderIP(tcVals); valid {
					return colabOneClientIPInfo{
						IP:       parsed.String(),
						Source:   "true-client-ip",
						Country:  country,
						ViaProxy: true,
						ProxyIP:  remoteStr,
					}
				}
				return colabOneClientIPInfo{
					IP:     remoteStr,
					Source: "remote-addr",
				}
			}
			if xffVals := r.Header.Values("X-Forwarded-For"); len(xffVals) > 0 {
				if parsed, valid := parseXForwardedForClientIP(xffVals); valid {
					return colabOneClientIPInfo{
						IP:       parsed.String(),
						Source:   "x-forwarded-for",
						Country:  country,
						ViaProxy: true,
						ProxyIP:  remoteStr,
					}
				}
			}
		}
		return colabOneClientIPInfo{
			IP:     remoteStr,
			Source: "remote-addr",
		}
	}
	remoteHost := strings.TrimSpace(r.RemoteAddr)
	if h, _, err := net.SplitHostPort(remoteHost); err == nil {
		remoteHost = h
	}
	remoteHost = strings.Trim(remoteHost, "[]")
	if remoteHost == "" {
		remoteHost = "unknown"
	}
	return colabOneClientIPInfo{
		IP:     remoteHost,
		Source: "remote-addr",
	}
}

func (w *ColabOneWebConsole) resolveClientIPInfo(r *http.Request) colabOneClientIPInfo {
	if !w.matchesPublicOriginHost(r) {
		return resolveClientIPInfoWithPredicate(r, false, nil)
	}
	return resolveClientIPInfoWithPredicate(r, true, w.isTrustedImmediateProxyAddr)
}

func canonicalizeShareIP(raw string) (string, bool) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return "", false
	}
	if h, _, err := net.SplitHostPort(trimmed); err == nil {
		trimmed = h
	}
	trimmed = strings.Trim(trimmed, "[]")
	parsed, err := netip.ParseAddr(trimmed)
	if err != nil || parsed.Zone() != "" {
		return "", false
	}
	return parsed.Unmap().String(), true
}

func sanitizeBoundedText(raw string, maxRunes int) string {
	clean := strings.TrimSpace(raw)
	if clean == "" {
		return ""
	}
	var b strings.Builder
	b.Grow(len(clean))
	count := 0
	for _, r := range clean {
		if r < 0x20 || r == 0x7f {
			if r == '\t' || r == '\n' || r == '\r' {
				b.WriteByte(' ')
				count++
			}
			continue
		}
		if maxRunes > 0 && count >= maxRunes {
			break
		}
		b.WriteRune(r)
		count++
	}
	return strings.TrimSpace(b.String())
}

func parseUserAgentDeviceLabel(ua string) string {
	clean := strings.TrimSpace(ua)
	if clean == "" {
		return ""
	}
	lower := strings.ToLower(clean)

	browser := "Browser"
	switch {
	case strings.Contains(lower, "micromessenger"):
		browser = "WeChat"
	case strings.Contains(lower, "dingtalk"):
		browser = "DingTalk"
	case strings.Contains(lower, "lark/") || strings.Contains(lower, "feishu"):
		browser = "Feishu"
	case strings.Contains(lower, "edg/") || strings.Contains(lower, "edga/") || strings.Contains(lower, "edgios/"):
		browser = "Edge"
	case strings.Contains(lower, "opr/") || strings.Contains(lower, "opera"):
		browser = "Opera"
	case strings.Contains(lower, "firefox/") || strings.Contains(lower, "fxios/"):
		browser = "Firefox"
	case strings.Contains(lower, "chrome/") || strings.Contains(lower, "crios/"):
		browser = "Chrome"
	case strings.Contains(lower, "safari/"):
		browser = "Safari"
	case strings.Contains(lower, "curl/"):
		browser = "curl"
	case strings.Contains(lower, "python"):
		browser = "Python"
	}

	osName := ""
	switch {
	case strings.Contains(lower, "iphone"):
		osName = "iPhone"
	case strings.Contains(lower, "ipad"):
		osName = "iPad"
	case strings.Contains(lower, "android"):
		osName = "Android"
	case strings.Contains(lower, "windows nt") || strings.Contains(lower, "win64"):
		osName = "Windows"
	case strings.Contains(lower, "macintosh") || strings.Contains(lower, "mac os x"):
		osName = "macOS"
	case strings.Contains(lower, "cros"):
		osName = "ChromeOS"
	case strings.Contains(lower, "linux"):
		osName = "Linux"
	}

	if osName == "" {
		return browser
	}
	return browser + " · " + osName
}

func generateShareSessionID(digest [32]byte) string {
	var raw [8]byte
	if _, err := rand.Read(raw[:]); err == nil {
		return hex.EncodeToString(raw[:])
	}
	return deriveFallbackShareSessionID(digest)
}

func deriveFallbackShareSessionID(digest [32]byte) string {
	h := sha256.New()
	_, _ = h.Write([]byte("colabone:wf_share_sid:v1:"))
	_, _ = h.Write(digest[:])
	sum := h.Sum(nil)
	return hex.EncodeToString(sum[:8])
}

func generateShareAuditID() string {
	var raw [8]byte
	if _, err := rand.Read(raw[:]); err == nil {
		return hex.EncodeToString(raw[:])
	}
	return fmt.Sprintf("%x", time.Now().UnixNano())
}

func sharePresencePriority(state string) int {
	switch state {
	case sharePresenceActive:
		return 3
	case sharePresenceIdle:
		return 2
	case sharePresenceBackground:
		return 1
	default:
		return 0
	}
}

func isShareTabAlive(tab colabOneShareTabPresence, now time.Time) bool {
	if tab.UpdatedAt.IsZero() {
		return false
	}
	delta := now.Sub(tab.UpdatedAt)
	if delta < -5*time.Second {
		return false
	}
	if tab.State == sharePresenceBackground {
		return delta <= workflowShareBackgroundOnlineWindow
	}
	return delta <= workflowShareActiveOnlineWindow
}

func resolveShareSessionPresence(s colabOneWorkflowShareSession, now time.Time) colabOneResolvedSharePresence {
	if !now.Before(s.expiresAt) {
		return colabOneResolvedSharePresence{State: sharePresenceOffline}
	}
	if len(s.tabs) > 0 {
		var best colabOneShareTabPresence
		bestID := ""
		bestPri := 0
		liveTabs := 0
		for tid, tab := range s.tabs {
			if !isShareTabAlive(tab, now) {
				continue
			}
			liveTabs++
			pri := sharePresencePriority(tab.State)
			better := false
			if pri != bestPri {
				better = pri > bestPri
			} else if !tab.LastActiveAt.Equal(best.LastActiveAt) {
				better = tab.LastActiveAt.After(best.LastActiveAt)
			} else if !tab.StateChangedAt.Equal(best.StateChangedAt) {
				better = tab.StateChangedAt.After(best.StateChangedAt)
			} else if bestID == "" || tid < bestID {
				better = true
			}
			if better {
				best = tab
				bestID = tid
				bestPri = pri
			}
		}
		if liveTabs > 0 && bestPri > 0 {
			return colabOneResolvedSharePresence{
				Online:         best.State == sharePresenceActive || best.State == sharePresenceIdle,
				State:          best.State,
				Visible:        best.Visible,
				Focused:        best.Focused,
				Activity:       best.Activity,
				ActivityKind:   best.ActivityKind,
				WorkflowID:     best.WorkflowID,
				StateChangedAt: best.StateChangedAt,
				TabCount:       liveTabs,
			}
		}
	}
	if s.hasReportedPresence {
		return colabOneResolvedSharePresence{State: sharePresenceOffline}
	}
	if s.lastSeen.IsZero() {
		return colabOneResolvedSharePresence{State: sharePresenceOffline}
	}
	delta := now.Sub(s.lastSeen)
	if delta >= -5*time.Second && delta <= workflowShareOnlineWindow {
		return colabOneResolvedSharePresence{
			Online:         true,
			State:          sharePresenceActive,
			Visible:        true,
			Focused:        true,
			StateChangedAt: s.createdAt,
			TabCount:       1,
		}
	}
	return colabOneResolvedSharePresence{State: sharePresenceOffline}
}

func isShareSessionOnline(s colabOneWorkflowShareSession, now time.Time) bool {
	return resolveShareSessionPresence(s, now).Online
}

func sanitizeShareTabID(raw string) string {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return ""
	}
	var b strings.Builder
	b.Grow(len(trimmed))
	count := 0
	for _, r := range trimmed {
		if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '-' || r == '_' {
			b.WriteRune(r)
			count++
			if count >= maxWorkflowShareTabIDRunes {
				break
			}
		}
	}
	return b.String()
}

func normalizeSharePresenceState(raw string, visible, focused *bool) (string, bool, bool) {
	state := strings.ToLower(strings.TrimSpace(raw))
	switch state {
	case sharePresenceOffline:
		return sharePresenceOffline, false, false
	case sharePresenceBackground:
		return sharePresenceBackground, false, false
	case sharePresenceIdle:
		v := true
		if visible != nil {
			v = *visible
		}
		if !v {
			return sharePresenceBackground, false, false
		}
		f := false
		if focused != nil {
			f = *focused
		}
		return sharePresenceIdle, true, f
	case sharePresenceActive:
		if visible != nil && !*visible {
			return sharePresenceBackground, false, false
		}
		f := true
		if focused != nil {
			f = *focused
		}
		if !f {
			return sharePresenceIdle, true, false
		}
		return sharePresenceActive, true, true
	default:
		if visible != nil && !*visible {
			return sharePresenceBackground, false, false
		}
		if focused != nil && !*focused {
			return sharePresenceIdle, true, false
		}
		return sharePresenceActive, true, true
	}
}

func normalizeShareActivityKind(raw string) string {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "home", "workflow", "outputs", "ai_config", "model_studio", "pose_studio", "running":
		return strings.ToLower(strings.TrimSpace(raw))
	default:
		return ""
	}
}

func (w *ColabOneWebConsole) handleSharePresence(
	rw http.ResponseWriter,
	r *http.Request,
	shareID, _ string,
	digest [32]byte,
) {
	r.Body = http.MaxBytesReader(rw, r.Body, maxWorkflowSharePresenceBodyBytes)
	dec := json.NewDecoder(r.Body)
	var req colabOneSharePresenceRequest
	if err := dec.Decode(&req); err != nil {
		var maxErr *http.MaxBytesError
		if errors.As(err, &maxErr) {
			writeJSONError(rw, http.StatusRequestEntityTooLarge, "请求体超出限制")
			return
		}
		writeJSONError(rw, http.StatusBadRequest, "在线状态参数格式无效")
		return
	}
	if err := dec.Decode(&struct{}{}); !errors.Is(err, io.EOF) {
		writeJSONError(rw, http.StatusBadRequest, "在线状态参数格式无效")
		return
	}

	tabID := sanitizeShareTabID(req.TabID)
	if tabID == "" {
		tabID = "default"
	}
	state, visible, focused := normalizeSharePresenceState(req.State, req.Visible, req.Focused)
	activityKind := normalizeShareActivityKind(req.ActivityKind)
	workflowID := sanitizeBoundedText(req.WorkflowID, maxWorkflowShareWorkflowIDRunes)
	activity := sanitizeBoundedText(req.Activity, maxWorkflowShareActivityRunes)
	now := w.now()

	w.mu.Lock()
	s, ok := w.shareSessions[digest]
	if !ok || s.shareID != shareID || !now.Before(s.expiresAt) {
		w.mu.Unlock()
		writeJSONError(rw, http.StatusUnauthorized, "未登录或分享会话已失效")
		return
	}
	s.hasReportedPresence = true
	if s.tabs == nil {
		s.tabs = make(map[string]colabOneShareTabPresence, 2)
	}
	// Prune stale tabs under lock.
	for tid, tab := range s.tabs {
		if !isShareTabAlive(tab, now) {
			delete(s.tabs, tid)
		}
	}
	if state == sharePresenceOffline {
		delete(s.tabs, tabID)
	} else {
		prev, existed := s.tabs[tabID]
		if !existed && len(s.tabs) >= maxWorkflowShareTabsPerSession {
			oldestID := ""
			var oldestAt time.Time
			for tid, tab := range s.tabs {
				if oldestID == "" || tab.UpdatedAt.Before(oldestAt) {
					oldestID = tid
					oldestAt = tab.UpdatedAt
				}
			}
			if oldestID != "" {
				delete(s.tabs, oldestID)
			}
		}
		changedAt := now
		if existed && prev.State == state && !prev.StateChangedAt.IsZero() {
			changedAt = prev.StateChangedAt
		}
		lastActiveAt := prev.LastActiveAt
		activityChanged := !existed ||
			prev.ActivityKind != activityKind ||
			prev.WorkflowID != workflowID ||
			prev.Activity != activity
		if !existed || lastActiveAt.IsZero() || activityChanged || (state == sharePresenceActive && prev.State != sharePresenceActive) {
			lastActiveAt = now
		}
		s.tabs[tabID] = colabOneShareTabPresence{
			State:          state,
			Visible:        visible,
			Focused:        focused,
			Activity:       activity,
			ActivityKind:   activityKind,
			WorkflowID:     workflowID,
			UpdatedAt:      now,
			StateChangedAt: changedAt,
			LastActiveAt:   lastActiveAt,
		}
		s.lastSeen = now
	}
	w.shareSessions[digest] = s
	w.mu.Unlock()

	w.maybeEmitSharePresenceChange()
	writeJSON(rw, http.StatusOK, map[string]any{"ok": true})
}

func isShareIPBlockedLocked(rec colabOneWorkflowShareRecord, rawIP string) bool {
	if len(rec.BlockedIPs) == 0 {
		return false
	}
	ip, ok := canonicalizeShareIP(rawIP)
	if !ok {
		return false
	}
	for _, entry := range rec.BlockedIPs {
		if entry.IP == ip {
			return true
		}
	}
	return false
}

func normalizeBlockedIPsList(entries []ColabOneWorkflowShareBlockedIP) []ColabOneWorkflowShareBlockedIP {
	if len(entries) == 0 {
		return nil
	}
	seen := make(map[string]bool, len(entries))
	out := make([]ColabOneWorkflowShareBlockedIP, 0, len(entries))
	for _, item := range entries {
		ip, ok := canonicalizeShareIP(item.IP)
		if !ok || seen[ip] {
			continue
		}
		seen[ip] = true
		out = append(out, ColabOneWorkflowShareBlockedIP{
			IP:        ip,
			BlockedAt: item.BlockedAt,
			Reason:    sanitizeBoundedText(item.Reason, maxWorkflowShareBlockReasonRunes),
			Country:   strings.ToUpper(sanitizeBoundedText(item.Country, 4)),
		})
		if len(out) >= maxWorkflowShareBlockedIPs {
			break
		}
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].BlockedAt != out[j].BlockedAt {
			return out[i].BlockedAt > out[j].BlockedAt
		}
		return out[i].IP < out[j].IP
	})
	return out
}

func (w *ColabOneWebConsole) workflowShareAuditLogsPath() string {
	dir := strings.TrimSpace(w.opts.ConfigDir)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, WorkflowShareAuditLogsFilename)
}

func (w *ColabOneWebConsole) loadWorkflowShareAuditLogs() {
	path := w.workflowShareAuditLogsPath()
	if path == "" {
		return
	}
	raw, err := os.ReadFile(path)
	if err != nil || len(raw) == 0 {
		return
	}
	var loaded colabOneWorkflowShareAuditLogsFile
	if err := json.Unmarshal(raw, &loaded); err != nil || loaded.Logs == nil {
		return
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return
	}
	if w.shareAuditLogs == nil {
		w.shareAuditLogs = make(map[string][]ColabOneWorkflowShareAuditEntry)
	}
	for shareID, entries := range loaded.Logs {
		if !workflowShareIDRe.MatchString(shareID) {
			continue
		}
		if _, exists := w.workflowShares[shareID]; !exists {
			continue
		}
		if len(entries) > maxWorkflowShareAuditEntriesPerShare {
			entries = entries[len(entries)-maxWorkflowShareAuditEntriesPerShare:]
		}
		cp := make([]ColabOneWorkflowShareAuditEntry, len(entries))
		copy(cp, entries)
		w.shareAuditLogs[shareID] = cp

		// Hydrate lastAction onto persisted sessions if missing (avoids extra Vault writes on every command).
		for i := len(cp) - 1; i >= 0; i-- {
			entry := cp[i]
			if entry.Actor != "guest" || entry.SessionID == "" || entry.Summary == "" {
				continue
			}
			for digest, s := range w.shareSessions {
				if s.shareID == shareID && s.sessionID == entry.SessionID && s.lastAction == "" {
					s.lastAction = entry.Summary
					if entry.Timestamp > 0 {
						s.lastActionAt = time.UnixMilli(entry.Timestamp)
					}
					w.shareSessions[digest] = s
					break
				}
			}
		}
	}
}

func (w *ColabOneWebConsole) persistWorkflowShareAuditLogs() {
	path := w.workflowShareAuditLogsPath()
	if path == "" {
		return
	}
	w.shareLogPersistMu.Lock()
	defer w.shareLogPersistMu.Unlock()

	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return
	}
	payload := colabOneWorkflowShareAuditLogsFile{
		Version: workflowShareAuditLogsVersion,
		Logs:    make(map[string][]ColabOneWorkflowShareAuditEntry, len(w.shareAuditLogs)),
	}
	for shareID, entries := range w.shareAuditLogs {
		if _, exists := w.workflowShares[shareID]; !exists || len(entries) == 0 {
			continue
		}
		cp := make([]ColabOneWorkflowShareAuditEntry, len(entries))
		copy(cp, entries)
		payload.Logs[shareID] = cp
	}
	w.mu.RUnlock()

	if len(payload.Logs) == 0 {
		_ = os.Remove(path)
		return
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return
	}
	data, err := json.Marshal(payload)
	if err != nil {
		return
	}
	tmpPath := fmt.Sprintf("%s.tmp.%d", path, time.Now().UnixNano())
	if err := os.WriteFile(tmpPath, data, 0o600); err != nil {
		return
	}
	if err := fsutil.RenameReplace(tmpPath, path); err != nil {
		_ = os.Remove(tmpPath)
	}
}

func (w *ColabOneWebConsole) appendWorkflowShareAuditLog(shareID string, entry ColabOneWorkflowShareAuditEntry) {
	shareID = strings.TrimSpace(shareID)
	if !workflowShareIDRe.MatchString(shareID) {
		return
	}
	now := w.now()
	if entry.ID == "" {
		entry.ID = generateShareAuditID()
	}
	if entry.Timestamp <= 0 {
		entry.Timestamp = now.UnixMilli()
	}
	if entry.Actor == "" {
		entry.Actor = "guest"
	}
	if entry.Category == "" {
		entry.Category = "workflow"
	}
	if entry.Outcome == "" {
		entry.Outcome = "ok"
	}
	entry.Summary = sanitizeBoundedText(sanitizeGuestBridgeError(entry.Summary), maxWorkflowShareAuditSummaryRunes)
	if entry.Detail != "" {
		entry.Detail = sanitizeBoundedText(sanitizeGuestBridgeError(entry.Detail), maxWorkflowShareAuditDetailRunes)
	}
	if entry.Device != "" {
		entry.Device = sanitizeBoundedText(entry.Device, 80)
	}
	if utf8.RuneCountInString(entry.Summary) == 0 {
		entry.Summary = entry.Action
	}

	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	if _, exists := w.workflowShares[shareID]; !exists {
		w.mu.Unlock()
		return
	}
	if w.shareAuditLogs == nil {
		w.shareAuditLogs = make(map[string][]ColabOneWorkflowShareAuditEntry)
	}
	list := append(w.shareAuditLogs[shareID], entry)
	if len(list) > maxWorkflowShareAuditEntriesPerShare {
		list = append([]ColabOneWorkflowShareAuditEntry(nil), list[len(list)-maxWorkflowShareAuditEntriesPerShare:]...)
	}
	w.shareAuditLogs[shareID] = list

	// Also stamp last action onto the originating guest session if present.
	if entry.Actor == "guest" && entry.SessionID != "" {
		for digest, s := range w.shareSessions {
			if s.shareID == shareID && s.sessionID == entry.SessionID {
				s.lastAction = entry.Summary
				s.lastActionAt = now
				w.shareSessions[digest] = s
				break
			}
		}
	}
	w.mu.Unlock()

	w.persistWorkflowShareAuditLogs()
}

func (w *ColabOneWebConsole) appendThrottledBlockedIPAuditLog(
	shareID string,
	ipInfo colabOneClientIPInfo,
	device string,
	sessionID string,
	action string,
	summary string,
	detail string,
) {
	now := w.now()
	throttleKey := shareID + "|" + ipInfo.IP + "|" + action
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	if w.shareBlockedLogThrottle == nil {
		w.shareBlockedLogThrottle = make(map[string]time.Time)
	}
	if prev, ok := w.shareBlockedLogThrottle[throttleKey]; ok && now.Sub(prev) < workflowShareBlockedLogCooldown {
		w.mu.Unlock()
		return
	}
	// Prune stale throttle keys opportunistically.
	if len(w.shareBlockedLogThrottle) > 512 {
		for k, ts := range w.shareBlockedLogThrottle {
			if now.Sub(ts) >= workflowShareBlockedLogCooldown {
				delete(w.shareBlockedLogThrottle, k)
			}
		}
	}
	w.shareBlockedLogThrottle[throttleKey] = now
	w.mu.Unlock()

	w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
		Actor:     "guest",
		Category:  "access",
		Action:    action,
		Outcome:   "blocked",
		SessionID: sessionID,
		ClientIP:  ipInfo.IP,
		IPSource:  ipInfo.Source,
		Country:   ipInfo.Country,
		Device:    device,
		Summary:   summary,
		Detail:    detail,
	})
}

func (w *ColabOneWebConsole) buildWorkflowShareSessionViewsLocked(
	shareID string,
	now time.Time,
	activeTasksBySession map[string]int,
) []ColabOneWorkflowShareSessionView {
	views := make([]ColabOneWorkflowShareSessionView, 0)
	for digest, s := range w.shareSessions {
		if s.shareID != shareID || !now.Before(s.expiresAt) {
			continue
		}
		sid := s.sessionID
		if sid == "" {
			sid = deriveFallbackShareSessionID(digest)
		}
		pres := resolveShareSessionPresence(s, now)
		lastActAt := int64(0)
		if !s.lastActionAt.IsZero() {
			lastActAt = s.lastActionAt.Unix()
		}
		presSince := int64(0)
		if !pres.StateChangedAt.IsZero() {
			presSince = pres.StateChangedAt.Unix()
		}
		views = append(views, ColabOneWorkflowShareSessionView{
			SessionID:           sid,
			ClientIP:            s.clientIP,
			IPSource:            s.ipSource,
			Country:             s.country,
			Device:              s.deviceLabel,
			UserAgent:           s.userAgent,
			Online:              pres.Online,
			PresenceState:       pres.State,
			PageVisible:         pres.Visible,
			PageFocused:         pres.Focused,
			CurrentActivity:     pres.Activity,
			CurrentActivityKind: pres.ActivityKind,
			CurrentWorkflowID:   pres.WorkflowID,
			PresenceSince:       presSince,
			TabCount:            pres.TabCount,
			CreatedAt:           s.createdAt.Unix(),
			LastSeen:            s.lastSeen.Unix(),
			LastAction:          s.lastAction,
			LastActionAt:        lastActAt,
			ActiveTasks:         activeTasksBySession[sid],
		})
	}
	sort.Slice(views, func(i, j int) bool {
		pi := sharePresencePriority(views[i].PresenceState)
		pj := sharePresencePriority(views[j].PresenceState)
		if pi != pj {
			return pi > pj
		}
		if views[i].Online != views[j].Online {
			return views[i].Online
		}
		if views[i].LastSeen != views[j].LastSeen {
			return views[i].LastSeen > views[j].LastSeen
		}
		return views[i].SessionID < views[j].SessionID
	})
	return views
}

func (w *ColabOneWebConsole) buildWorkflowShareAuditLogsCopyLocked(shareID string) []ColabOneWorkflowShareAuditEntry {
	src := w.shareAuditLogs[shareID]
	if len(src) == 0 {
		return []ColabOneWorkflowShareAuditEntry{}
	}
	// Return newest-first for UI timeline rendering.
	out := make([]ColabOneWorkflowShareAuditEntry, len(src))
	for i := range src {
		out[len(src)-1-i] = src[i]
	}
	return out
}

func (w *ColabOneWebConsole) snapshotOnlineCountsLocked(now time.Time) map[string]int {
	current := make(map[string]int, len(w.workflowShares))
	for _, s := range w.shareSessions {
		if isShareSessionOnline(s, now) {
			if rec, ok := w.workflowShares[s.shareID]; ok && rec.RevokedAt == 0 {
				current[s.shareID]++
			}
		}
	}
	return current
}

func (w *ColabOneWebConsole) snapshotPresenceSignatureLocked(now time.Time) string {
	parts := make([]string, 0, len(w.shareSessions))
	for digest, s := range w.shareSessions {
		rec, ok := w.workflowShares[s.shareID]
		if !ok || rec.RevokedAt > 0 {
			continue
		}
		pres := resolveShareSessionPresence(s, now)
		if pres.State == sharePresenceOffline {
			continue
		}
		sid := s.sessionID
		if sid == "" {
			sid = deriveFallbackShareSessionID(digest)
		}
		parts = append(parts, fmt.Sprintf("%s|%s|%s|%s|%s|%s|%d",
			s.shareID,
			sid,
			pres.State,
			pres.ActivityKind,
			pres.WorkflowID,
			pres.Activity,
			pres.TabCount,
		))
	}
	if len(parts) == 0 {
		return ""
	}
	sort.Strings(parts)
	return strings.Join(parts, "\n")
}

// maybeEmitSharePresenceChange checks whether per-share online/background presence or live
// visitor activity has changed since the last broadcast and pushes a live WorkflowSharesState event.
func (w *ColabOneWebConsole) maybeEmitSharePresenceChange() {
	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return
	}
	cfgSnapshot := w.cfg
	w.mu.RUnlock()
	lanBase := w.resolveWorkflowShareLANBase(nil, cfgSnapshot)

	now := w.now()
	var emittedState ColabOneWorkflowShareListState
	var onChange func(ColabOneWorkflowShareListState)
	changed := false

	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	if len(w.shareSessions) == 0 && len(w.shareLastOnlineCounts) == 0 && w.shareLastPresenceSig == "" {
		w.mu.Unlock()
		return
	}
	// Opportunistically prune expired tab entries under write lock so disconnected sessions stay bounded.
	for digest, s := range w.shareSessions {
		if len(s.tabs) == 0 {
			continue
		}
		pruned := false
		for tid, tab := range s.tabs {
			if !isShareTabAlive(tab, now) {
				delete(s.tabs, tid)
				pruned = true
			}
		}
		if pruned {
			w.shareSessions[digest] = s
		}
	}
	current := w.snapshotOnlineCountsLocked(now)
	sig := w.snapshotPresenceSignatureLocked(now)
	if w.shareLastOnlineCounts == nil {
		w.shareLastOnlineCounts = make(map[string]int)
	}
	if sig != w.shareLastPresenceSig || len(current) != len(w.shareLastOnlineCounts) {
		changed = true
	} else {
		for sid, cnt := range current {
			if w.shareLastOnlineCounts[sid] != cnt {
				changed = true
				break
			}
		}
	}
	if changed {
		w.shareLastOnlineCounts = current
		w.shareLastPresenceSig = sig
		w.sharePresenceVersion++
		if w.opts.OnWorkflowSharesChange != nil {
			effectiveLANBase := ""
			if w.cfg.PublicOrigin == "" && w.cfg.BindMode == BindModeLAN && w.cfg.Port == cfgSnapshot.Port {
				effectiveLANBase = lanBase
			}
			emittedState = w.buildWorkflowSharesStateLocked(effectiveLANBase, now)
			onChange = w.opts.OnWorkflowSharesChange
		}
	}
	w.mu.Unlock()

	if changed && onChange != nil {
		onChange(emittedState)
	}
}

func describeGuestShareCommand(action string, payload map[string]any) (category, auditAction, summary, workflowID, outputID string, shouldLog bool) {
	switch action {
	case "ai.providers.get", "fashion.models.list", "fashion.models.asset",
		"comfyui.tts.preview.cache.lookup", "comfyui.tts.preview.cache.read",
		"comfyui.output.asset", "workflow.presets.list":
		return "", "", "", "", "", false
	case "comfyui.start":
		return "gpu", "comfyui.start", "启动远端 ComfyUI 服务", "", "", true
	case "comfyui.input.upload":
		fname := strings.TrimSpace(shareAsString(payload["filename"]))
		if fname != "" {
			return "workflow", "input.upload", fmt.Sprintf("上传输入素材：%s", fname), "", "", true
		}
		return "workflow", "input.upload", "上传输入素材", "", "", true
	case "comfyui.run":
		wfID := strings.TrimSpace(shareAsString(payload["workflow_id"]))
		ov := shareAsMap(payload["overrides"])
		eng := strings.TrimSpace(shareAsString(ov["pipeline.tryon_engine"]))
		summaryText := "提交运行工作流"
		if wfID != "" {
			summaryText = fmt.Sprintf("提交运行工作流：%s", wfID)
		}
		if eng != "" {
			summaryText += fmt.Sprintf("（%s）", eng)
		}
		return "workflow", "workflow.run", summaryText, wfID, "", true
	case "task.cancel":
		tid := strings.TrimSpace(shareAsString(payload["task_id"]))
		if tid == "" {
			tid = strings.TrimSpace(shareAsString(payload["id"]))
		}
		return "workflow", "task.cancel", fmt.Sprintf("取消任务 %s", tid), "", "", true
	case "comfyui.queue.clear":
		return "workflow", "queue.clear", "清空排队中的工作流任务", "", "", true
	case "comfyui.tts.preview":
		return "workflow", "tts.preview", "生成语音试听预览", "", "", true
	case "comfyui.output.delete":
		oid := strings.ToLower(strings.TrimSpace(shareAsString(payload["id"])))
		return "output", "output.delete", fmt.Sprintf("删除作品 %s", shortShareObjectID(oid)), "", oid, true
	case "comfyui.output.export_drive":
		oid := strings.ToLower(strings.TrimSpace(shareAsString(payload["id"])))
		return "output", "output.export_drive", fmt.Sprintf("导出作品到宿主云盘 %s", shortShareObjectID(oid)), "", oid, true
	case "ai.providers.save":
		pid := strings.TrimSpace(shareAsString(payload["provider_id"]))
		return "ai", "ai_provider.save", fmt.Sprintf("保存外部 AI API 配置（%s）", pid), "", "", true
	case "ai.providers.clear":
		pid := strings.TrimSpace(shareAsString(payload["provider_id"]))
		return "ai", "ai_provider.clear", fmt.Sprintf("清除外部 AI API 配置（%s）", pid), "", "", true
	case "ai.providers.test":
		pid := strings.TrimSpace(shareAsString(payload["provider_id"]))
		return "ai", "ai_provider.test", fmt.Sprintf("测试外部 AI API 连接（%s）", pid), "", "", true
	case "ai.prompts.generate":
		return "ai", "ai.prompts", "调用 AI 润色/生成提示词", "", "", true
	case "anime.cast.save":
		return "ai", "anime_cast.save", "保存 2D 动漫角色/场景定妆资产", "anime-drama-2d", "", true
	case "anime.cast.delete":
		return "ai", "anime_cast.delete", "删除 2D 动漫定妆资产", "anime-drama-2d", "", true
	case "anime.cast.generate_views":
		return "ai", "anime_cast.generate_views", "AI 扩展 2D 角色多视图定妆照", "anime-drama-2d", "", true
	case "anime.projects.save":
		return "workflow", "anime_project.save", "保存 2D 漫剧分镜项目", "anime-drama-2d", "", true
	case "anime.projects.delete":
		return "workflow", "anime_project.delete", "删除 2D 漫剧分镜项目", "anime-drama-2d", "", true
	case "anime.director.breakdown":
		return "ai", "anime_director.breakdown", "AI 导演拆解漫剧分镜脚本", "anime-drama-2d", "", true
	case "anime.keyframe.generate":
		return "workflow", "anime_keyframe.generate", "生成 2D 漫剧分镜关键帧", "anime-drama-2d", "", true
	case "anime.keyframe.edit":
		return "workflow", "anime_keyframe.edit", "局部精修 2D 漫剧分镜关键帧", "anime-drama-2d", "", true
	case "audio.library.save":
		return "workflow", "audio_library.save", "保存音频至访客声音素材库", "", "", true
	case "audio.library.update":
		return "workflow", "audio_library.update", "更新访客声音素材元信息", "", "", true
	case "audio.library.delete":
		return "workflow", "audio_library.delete", "删除访客声音素材", "", "", true
	case "audio.library.import_output":
		return "workflow", "audio_library.import_output", "导入提取成果至访客声音素材库", "audio-extract-studio", "", true
	case "audio.library.apply_to_anime_cast":
		return "workflow", "audio_library.apply_anime_cast", "将声音素材绑定至动漫角色声纹", "anime-drama-2d", "", true
	case "audio.extract.probe":
		return "workflow", "audio_extract.probe", "解析源音视频并检测片中人物头像", "audio-extract-studio", "", true
	case "audio.extract.sam3_preview":
		return "workflow", "audio_extract.sam3_preview", "预览 Meta SAM 3 视频画布选区掩码", "audio-extract-studio", "", true
	case "fashion.models.save":
		name := strings.TrimSpace(shareAsString(payload["name"]))
		if name != "" {
			return "ai", "fashion_model.save", fmt.Sprintf("保存访客模特：%s", name), "fashion-tryon-h3", "", true
		}
		return "ai", "fashion_model.save", "保存访客模特", "fashion-tryon-h3", "", true
	case "fashion.models.delete":
		mid := strings.TrimSpace(shareAsString(payload["id"]))
		return "ai", "fashion_model.delete", fmt.Sprintf("删除访客模特 %s", shortShareObjectID(mid)), "fashion-tryon-h3", "", true
	case "fashion.model.generate_hero":
		return "ai", "fashion_model.generate_hero", "AI 生成模特主图", "fashion-tryon-h3", "", true
	case "fashion.model.generate_views":
		return "ai", "fashion_model.generate_views", "AI 生成模特多视角图", "fashion-tryon-h3", "", true
	case "fashion.tryon.run_api":
		eng := strings.TrimSpace(shareAsString(payload["engine"]))
		if eng == "" {
			eng = strings.TrimSpace(shareAsString(payload["provider_id"]))
		}
		summaryText := "提交外部 API 模特换装棚拍"
		if eng != "" {
			summaryText = fmt.Sprintf("提交外部 API 模特换装棚拍（%s）", eng)
		}
		return "workflow", "workflow.run_api", summaryText, "fashion-tryon-h3", "", true
	case "share.gpu.settings":
		gpu := strings.TrimSpace(shareAsString(payload["gpu"]))
		if gpu != "" {
			return "gpu", "gpu.settings", fmt.Sprintf("更新共享 GPU 规格/释放策略（%s）", gpu), "", "", true
		}
		return "gpu", "gpu.settings", "更新共享 GPU 自动释放设置", "", "", true
	case "runtime.start":
		gpu := strings.TrimSpace(shareAsString(payload["gpu"]))
		if gpu != "" {
			return "gpu", "gpu.start", fmt.Sprintf("启动共享 GPU 实例（%s）", gpu), "", "", true
		}
		return "gpu", "gpu.start", "启动共享 GPU 实例", "", "", true
	case "runtime.start.cancel":
		return "gpu", "gpu.start_cancel", "取消启动共享 GPU 实例", "", "", true
	case "runtime.release":
		return "gpu", "gpu.release", "主动释放共享 GPU 实例", "", "", true
	case "comfyui.auto_release":
		enabled := shareAsBool(payload["enabled"])
		if enabled {
			return "gpu", "gpu.auto_release", "开启完成后自动释放 GPU", "", "", true
		}
		return "gpu", "gpu.auto_release", "关闭完成后自动释放 GPU", "", "", true
	case "workflow.presets.save":
		name := strings.TrimSpace(shareAsString(payload["name"]))
		wfID := strings.TrimSpace(shareAsString(payload["workflow_id"]))
		if name != "" {
			return "workflow", "preset.save", fmt.Sprintf("保存工作流参数模板：%s", name), wfID, "", true
		}
		return "workflow", "preset.save", "保存工作流参数模板", wfID, "", true
	case "workflow.presets.delete":
		pid := strings.TrimSpace(shareAsString(payload["id"]))
		return "workflow", "preset.delete", fmt.Sprintf("删除工作流参数模板 %s", shortShareObjectID(pid)), "", "", true
	default:
		return "workflow", action, fmt.Sprintf("执行操作：%s", action), "", "", true
	}
}

func shortShareObjectID(id string) string {
	clean := strings.TrimSpace(id)
	if len(clean) > 8 {
		return clean[:8]
	}
	return clean
}

type auditCaptureResponseWriter struct {
	http.ResponseWriter
	status int
	body   []byte
}

func (c *auditCaptureResponseWriter) WriteHeader(code int) {
	if c.status == 0 {
		c.status = code
	}
	c.ResponseWriter.WriteHeader(code)
}

func (c *auditCaptureResponseWriter) Write(p []byte) (int, error) {
	if c.status == 0 {
		c.status = http.StatusOK
	}
	if len(c.body) < 4096 {
		rem := 4096 - len(c.body)
		if len(p) <= rem {
			c.body = append(c.body, p...)
		} else {
			c.body = append(c.body, p[:rem]...)
		}
	}
	return c.ResponseWriter.Write(p)
}

func (c *auditCaptureResponseWriter) Flush() {
	if f, ok := c.ResponseWriter.(http.Flusher); ok {
		f.Flush()
	}
}

func extractAuditJSONError(body []byte) string {
	if len(body) == 0 {
		return ""
	}
	var parsed map[string]any
	if json.Unmarshal(body, &parsed) == nil && parsed != nil {
		if msg := strings.TrimSpace(shareAsString(parsed["error"])); msg != "" {
			return msg
		}
		if msg := strings.TrimSpace(shareAsString(parsed["message"])); msg != "" {
			return msg
		}
	}
	return ""
}

func extractAuditJSONTaskID(body []byte) string {
	if len(body) == 0 {
		return ""
	}
	var parsed map[string]any
	if json.Unmarshal(body, &parsed) == nil && parsed != nil {
		if tid := strings.TrimSpace(shareAsString(parsed["task_id"])); tid != "" {
			return tid
		}
		if task := shareAsMap(parsed["task"]); task != nil {
			if tid := strings.TrimSpace(shareAsString(task["id"])); tid != "" {
				return tid
			}
		}
		if tid := strings.TrimSpace(shareAsString(parsed["id"])); outputIDRe.MatchString(tid) {
			return tid
		}
	}
	return ""
}
