package provider

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// logColabOneKernelActivity samples Jupyter's view, not the detached service's
// ready state. It runs before the health probe and outside slot.mu so a long
// execution can be observed as busy. This is diagnostic evidence, not a lease
// renewal or a statement about Google's private runtime reclamation policy.
func (p *ColabOneProvider) logColabOneKernelActivity(ctx context.Context, session *ColabOneSessionState) {
	if p.outboundRPCLogFn == nil || session == nil || session.KernelID == "" || session.URL == "" || p.closed.Load() {
		return
	}
	started := time.Now()
	path := "/api/kernels/" + url.PathEscape(session.KernelID)
	ev := ColabOneOutboundRPCEvent{
		Component: "jupyter_activity", Protocol: "http", Method: http.MethodGet,
		Path: path, Endpoint: session.Endpoint,
	}
	defer func() {
		ev.Duration = time.Since(started)
		p.outboundRPCLogFn(ev)
	}()

	probeCtx, cancel := context.WithTimeout(ctx, 3*time.Second)
	stopWatch := p.cancelOnClose(cancel)
	defer stopWatch()
	defer cancel()
	req, err := http.NewRequestWithContext(probeCtx, http.MethodGet, strings.TrimRight(session.URL, "/")+path, nil)
	if err != nil {
		ev.Error = "kernel_activity_invalid_url"
		return
	}
	req.Header.Set("X-Colab-Client-Agent", "colab-cli")
	req.Header.Set("X-Colab-Runtime-Proxy-Token", session.Token)
	req.Header.Set("Authorization", "Bearer "+session.Token)
	resp, err := p.httpClient.Do(req)
	if err != nil {
		// Do not copy transport errors: they may contain URLs or credentials.
		ev.Error = "kernel_activity_transport_error"
		if probeCtx.Err() != nil {
			ev.Error = "kernel_activity_cancelled_or_timeout"
		}
		return
	}
	defer resp.Body.Close()
	ev.StatusCode = resp.StatusCode
	if resp.StatusCode != http.StatusOK {
		ev.Error = "kernel_activity_http_error"
		return
	}
	const maxBody = 16 * 1024
	raw, err := io.ReadAll(io.LimitReader(resp.Body, maxBody+1))
	if err != nil || len(raw) > maxBody {
		ev.Error = "kernel_activity_body_error"
		return
	}
	ev.Detail, err = colabOneKernelActivityDetail(raw, p.now())
	if err != nil {
		ev.Error = "kernel_activity_invalid_response"
		return
	}
	ev.OK = true
}

// Only normalized state, counts and timestamps are retained. Kernel names,
// arbitrary response fields, URLs and execution contents never enter the log.
func colabOneKernelActivityDetail(raw []byte, now time.Time) (string, error) {
	var model struct {
		State        string `json:"execution_state"`
		Connections  *int   `json:"connections"`
		LastActivity string `json:"last_activity"`
	}
	if err := json.Unmarshal(raw, &model); err != nil {
		return "", err
	}
	detail := make(map[string]any)
	switch model.State {
	case "starting", "idle", "busy", "restarting", "dead":
		detail["execution_state"] = model.State
	}
	if model.Connections != nil && *model.Connections >= 0 && *model.Connections <= 1000000 {
		detail["connections"] = *model.Connections
	}
	if last, err := time.Parse(time.RFC3339Nano, model.LastActivity); err == nil {
		detail["last_activity"] = last.UTC().Format(time.RFC3339Nano)
		// Signed age preserves clock skew instead of implying a stale kernel.
		detail["activity_age_ms"] = now.Sub(last).Milliseconds()
	}
	if len(detail) == 0 {
		return "", errors.New("missing kernel activity fields")
	}
	detail["before_probe"] = true
	encoded, err := json.Marshal(detail)
	return string(encoded), err
}
