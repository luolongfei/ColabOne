package provider

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// ColabOneServiceKernel owns a separate channel and execution lock. Closing a
// desktop connection does not shut down this remote kernel or the service.
type ColabOneServiceKernel struct {
	kernelSlot
	ctx       context.Context
	cancel    context.CancelFunc
	execution *colabOneServiceExecution
}

type colabOneServiceExecution struct {
	signal chan colabOneServiceSignal
	done   chan struct{}
}

type colabOneServiceSignal struct {
	Event     string `json:"event"`
	KernelID  string `json:"kernel_id"`
	SessionID string `json:"session_id"`
}

func (p *ColabOneProvider) enableColabOneServiceSupervision(endpoint string) error {
	p.stateMu.Lock()
	defer p.stateMu.Unlock()
	order, sessions := p.sessionsOrderedLocked()
	s, ok := sessions[endpoint]
	if !ok || p.closed.Load() {
		return ErrProviderClosed
	}
	if s.ServiceSupervision {
		return nil
	}
	s.ServiceSupervision = true
	sessions[endpoint] = s
	rOrder, remotes := p.remotesOrderedLocked()
	return p.writeStateLocked(order, sessions, rOrder, remotes, "")
}

func (p *ColabOneProvider) observeColabOneServiceSupport(endpoint, path string, result any) {
	path = strings.Trim(path, "/")
	if path != "snapshot" && path != "status" {
		return
	}
	value, _ := result.(map[string]any)
	if path == "snapshot" {
		value, _ = value["runtime"].(map[string]any)
	}
	if value["service_supervision"] == true {
		_ = p.enableColabOneServiceSupervision(endpoint)
	}
}

func (p *ColabOneProvider) serviceKernelSlot(endpoint string) (*ColabOneServiceKernel, error) {
	p.serviceMu.Lock()
	defer p.serviceMu.Unlock()
	if p.closed.Load() {
		return nil, ErrProviderClosed
	}
	if p.serviceKernels == nil {
		p.serviceKernels = make(map[string]*ColabOneServiceKernel)
	}
	if slot := p.serviceKernels[endpoint]; slot != nil {
		return slot, nil
	}
	ctx, cancel := context.WithCancel(context.Background())
	slot := &ColabOneServiceKernel{ctx: ctx, cancel: cancel}
	p.serviceKernels[endpoint] = slot
	return slot, nil
}

func (p *ColabOneProvider) saveColabOneServiceIdentity(endpoint string, slot *ColabOneServiceKernel, kid, sid string) error {
	p.stateMu.Lock()
	defer p.stateMu.Unlock()
	order, sessions := p.sessionsOrderedLocked()
	s, ok := sessions[endpoint]
	if !ok || p.closed.Load() || slot.clearing.Load() {
		return ErrProviderClosed
	}
	if kid != "" && kid == s.KernelID {
		return errors.New("service kernel must be separate from control kernel")
	}
	s.ServiceKernelID, s.ServiceSessionID = kid, sid
	sessions[endpoint] = s
	rOrder, remotes := p.remotesOrderedLocked()
	return p.writeStateLocked(order, sessions, rOrder, remotes, "")
}

// ensureColabOneServiceKernel never boots/restarts inference. On reconnect it
// inspects the persisted kernel first: busy means attach only, idle means start
// supervision, and only a confirmed 404/dead permits a replacement kernel.
// Token refresh alone does not tear down a healthy long-lived WebSocket.
func (p *ColabOneProvider) ensureColabOneServiceKernel(ctx context.Context, endpoint string) error {
	if ctx == nil {
		ctx = context.Background()
	}
	err := p.ensureColabOneServiceKernelOnce(ctx, endpoint)
	if status := httpStatusCode(err); status == 401 || status == 403 {
		// Refresh outside the service slot lock: an assignments response may
		// clear a vanished VM and close both kernel roles.
		fresh, refreshErr := p.Session(ctx, true, endpoint, true)
		if refreshErr != nil {
			return refreshErr
		}
		if fresh == nil {
			return nil
		}
		return p.ensureColabOneServiceKernelOnce(ctx, endpoint)
	}
	return err
}

func (p *ColabOneProvider) ensureColabOneServiceKernelOnce(ctx context.Context, endpoint string) error {
	if ctx == nil {
		ctx = context.Background()
	}
	session, err := p.Session(ctx, false, endpoint, false)
	if err != nil || session == nil || !session.ServiceSupervision {
		return err
	}
	slot, err := p.serviceKernelSlot(endpoint)
	if err != nil {
		return err
	}
	slot.mu.Lock()
	defer slot.mu.Unlock()
	if slot.clearing.Load() || p.closed.Load() {
		return ErrProviderClosed
	}
	// Re-read after locking; callbacks or an overlapping recovery may have
	// persisted an identity since the first snapshot was taken.
	session, err = p.Session(ctx, false, endpoint, false)
	if err != nil || session == nil {
		return err
	}
	if session.ServiceKernelID != "" && session.ServiceKernelID == session.KernelID {
		return errors.New("service kernel conflicts with control kernel")
	}
	state := "idle"
	if session.ServiceKernelID != "" {
		probeCtx, probeCancel := context.WithTimeout(ctx, 3*time.Second)
		stopProbe := context.AfterFunc(slot.ctx, probeCancel)
		state, err = p.colabOneServiceKernelState(probeCtx, session)
		stopProbe()
		probeCancel()
		if err != nil {
			return err
		} // HTTP/auth/transport failures are not VM loss.
		if state == "missing" || state == "dead" {
			p.closeKernelSlotLocked(&slot.kernelSlot)
			slot.execution = nil
			if err := p.saveColabOneServiceIdentity(endpoint, slot, "", ""); err != nil {
				return err
			}
			session.ServiceKernelID, session.ServiceSessionID = "", ""
			state = "idle"
		}
	}
	connectTimeout := 15 * time.Second
	if session.ServiceKernelID == "" {
		// Creating a kernel (initial or replacement after confirmed missing/dead)
		// can take longer than reconnecting an existing one.
		connectTimeout = 60 * time.Second
	}
	connectCtx, cancel := context.WithTimeout(ctx, connectTimeout)
	defer cancel()
	stop := context.AfterFunc(slot.ctx, cancel)
	defer stop()
	rt := slot.getRuntime()
	if rt != nil {
		connected := true
		if probe, ok := rt.(interface{ IsConnected() bool }); ok {
			connected = probe.IsConnected()
		}
		if !connected || rt.KernelID() != session.ServiceKernelID || slot.key.url != session.URL {
			p.closeKernelSlotLocked(&slot.kernelSlot)
			slot.execution = nil
			rt = nil
		}
	}
	if rt == nil {
		if p.kernelFactory == nil {
			return errors.New("service kernel factory unavailable")
		}
		kid, sid := session.ServiceKernelID, session.ServiceSessionID
		var persistErr error
		rt = p.kernelFactory(KernelOptions{
			ServerURL: session.URL, ProxyToken: session.Token, SessionName: "colabone-service",
			KernelID: kid, SessionID: sid,
			OnKernelStarted:  func(id string) { kid = id; persistErr = p.saveColabOneServiceIdentity(endpoint, slot, kid, sid) },
			OnSessionStarted: func(id string) { sid = id; persistErr = p.saveColabOneServiceIdentity(endpoint, slot, kid, sid) },
		})
		if rt == nil {
			return errors.New("service kernel factory unavailable")
		}
		slot.setRuntime(rt)
		slot.key = kernelKey{endpoint: endpoint, url: session.URL, token: session.Token}
		if slot.clearing.Load() || p.closed.Load() {
			rt.Abort()
			return ErrProviderClosed
		}
		if err := rt.Start(connectCtx); err != nil {
			p.closeKernelSlotLocked(&slot.kernelSlot)
			return err
		}
		if persistErr != nil {
			p.closeKernelSlotLocked(&slot.kernelSlot)
			return persistErr
		}
		if rt.KernelID() == "" {
			p.closeKernelSlotLocked(&slot.kernelSlot)
			return errors.New("service kernel identity missing")
		}
		// Start may recover a kernel which disappeared between GET and connect.
		if session.ServiceKernelID != rt.KernelID() {
			state = "idle"
		}
		if err := p.saveColabOneServiceIdentity(endpoint, slot, rt.KernelID(), rt.SessionID()); err != nil {
			p.closeKernelSlotLocked(&slot.kernelSlot)
			return err
		}
		p.logColabOneServiceEvent(endpoint, "connected", true)
	}
	if state == "busy" {
		return nil
	}
	if state != "idle" {
		return fmt.Errorf("service kernel is %s", state)
	}
	if slot.execution != nil {
		select {
		case <-slot.execution.done:
			slot.execution = nil
		default:
			return nil
		}
	}
	run := &colabOneServiceExecution{signal: make(chan colabOneServiceSignal, 1), done: make(chan struct{})}
	slot.execution = run
	code := fmt.Sprintf("import sys\nif '/content/colabone' not in sys.path: sys.path.insert(0, '/content/colabone')\nfrom server.service_supervisor import supervise_colabone_service\nsupervise_colabone_service(%s, %s, %s)\n", pyStringLiteral(endpoint), pyStringLiteral(rt.KernelID()), pyStringLiteral(rt.SessionID()))
	go p.runColabOneServiceSupervisor(slot.ctx, endpoint, rt, code, run)
	select {
	case signal := <-run.signal:
		if signal.Event == "ready" {
			return nil
		}
		if signal.Event == "owner" && colabOneKernelIdentityValid(signal.KernelID) && colabOneKernelIdentityValid(signal.SessionID) && signal.KernelID != rt.KernelID() {
			// A surviving supervisor won the remote process lock. Adopt it on
			// the next heartbeat instead of starting another service or loop.
			select {
			case <-run.done:
			case <-connectCtx.Done():
				rt.Abort()
				stopCtx, stopCancel := context.WithTimeout(context.Background(), 5*time.Second)
				_ = rt.Stop(stopCtx, true)
				stopCancel()
				slot.setRuntime(nil)
				slot.key = kernelKey{}
				slot.execution = nil
				return connectCtx.Err()
			}
			if err := p.saveColabOneServiceIdentity(endpoint, slot, signal.KernelID, signal.SessionID); err != nil {
				return err
			}
			stopCtx, stopCancel := context.WithTimeout(context.Background(), 5*time.Second)
			_ = rt.Stop(stopCtx, true) // Only our completed duplicate supervisor kernel.
			stopCancel()
			slot.setRuntime(nil)
			slot.key = kernelKey{}
			slot.execution = nil
			p.logColabOneServiceEvent(endpoint, "owner_recovered", true)
			return nil
		}
		return errors.New("service supervision did not become ready")
	case <-connectCtx.Done():
		// Delivery is uncertain: keep the persisted ID and probe before retry.
		rt.Abort()
		return connectCtx.Err()
	}
}

// The control execution has already succeeded when Heartbeat reaches this
// maintenance step. A failed service status/recovery request is not evidence
// that inference or the independent control connection has disconnected.
func (p *ColabOneProvider) maintainColabOneServiceKernel(ctx context.Context, endpoint string) error {
	err := p.ensureColabOneServiceKernel(ctx, endpoint)
	if err == nil {
		return nil
	}
	if p.closed.Load() || errors.Is(err, ErrProviderClosed) {
		return ErrProviderClosed
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	p.logColabOneServiceEvent(endpoint, "recovery_deferred", false)
	return nil
}

func colabOneKernelIdentityValid(id string) bool {
	if len(id) == 0 || len(id) > 128 {
		return false
	}
	for _, r := range id {
		if !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || r == '-' || r == '_') {
			return false
		}
	}
	return true
}

func (p *ColabOneProvider) runColabOneServiceSupervisor(ctx context.Context, endpoint string, rt KernelClient, code string, run *colabOneServiceExecution) {
	defer close(run.done)
	buf := ""
	_, err := rt.ExecuteCode(ctx, code, ExecuteOptions{Timeout: 0, DiscardOutputs: true, OutputHook: func(out KernelOutput) {
		if out.Name == "stderr" || out.OutputType != "stream" {
			return
		}
		buf += out.Text
		for {
			i := strings.IndexByte(buf, '\n')
			if i < 0 {
				break
			}
			line := strings.TrimSpace(buf[:i])
			buf = buf[i+1:]
			if !strings.HasPrefix(line, "COLABONE_SERVICE=") {
				continue
			}
			var signal colabOneServiceSignal
			if json.Unmarshal([]byte(strings.TrimPrefix(line, "COLABONE_SERVICE=")), &signal) != nil {
				continue
			}
			switch signal.Event {
			case "ready", "owner", "owner_unknown", "stopped", "identity_changed", "service_lost":
				select {
				case run.signal <- signal:
				default:
				}
			case "health_unavailable", "recovered":
			default:
				continue
			}
			p.logColabOneServiceEvent(endpoint, signal.Event, signal.Event == "ready" || signal.Event == "recovered" || signal.Event == "stopped" || signal.Event == "owner")
		}
		if len(buf) > 8192 {
			buf = ""
		}
	}})
	event := "execution_finished"
	ok := err == nil
	if err != nil {
		event = "connection_lost"
	}
	if ctx.Err() != nil {
		// A deliberate local close is not evidence of a remote service failure.
		event, ok = "detached", true
	}
	p.logColabOneServiceEvent(endpoint, event, ok)
	select {
	case run.signal <- colabOneServiceSignal{Event: event}:
	default:
	}
}

func (p *ColabOneProvider) colabOneServiceKernelState(ctx context.Context, session *ColabOneSessionState) (string, error) {
	started := time.Now()
	path := "/api/kernels/" + url.PathEscape(session.ServiceKernelID)
	ev := ColabOneOutboundRPCEvent{Component: "service_kernel", Protocol: "http", Method: http.MethodGet, Path: path, Endpoint: session.Endpoint}
	defer func() {
		if p.outboundRPCLogFn != nil {
			ev.Duration = time.Since(started)
			p.outboundRPCLogFn(ev)
		}
	}()
	req, err := http.NewRequestWithContext(ctx, "GET", strings.TrimRight(session.URL, "/")+path, nil)
	if err != nil {
		ev.Error = "service_kernel_invalid_url"
		return "", errors.New("invalid service kernel URL")
	}
	req.Header.Set("X-Colab-Client-Agent", "colab-cli")
	req.Header.Set("X-Colab-Runtime-Proxy-Token", session.Token)
	req.Header.Set("Authorization", "Bearer "+session.Token)
	resp, err := p.httpClient.Do(req)
	if err != nil {
		ev.Error = "service_kernel_transport_error"
		return "", errors.New("service kernel status unavailable")
	}
	defer resp.Body.Close()
	ev.StatusCode = resp.StatusCode
	if resp.StatusCode == 404 {
		ev.Error = "service_kernel_missing"
		return "missing", nil
	}
	if resp.StatusCode != 200 {
		ev.Error = "service_kernel_http_error"
		return "", &ColabRequestError{StatusCode: resp.StatusCode, Method: "GET"}
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 16385))
	if err != nil || len(raw) > 16384 {
		ev.Error = "service_kernel_body_error"
		return "", errors.New("invalid service kernel status")
	}
	var model struct {
		State string `json:"execution_state"`
	}
	if json.Unmarshal(raw, &model) != nil {
		ev.Error = "service_kernel_invalid_response"
		return "", errors.New("invalid service kernel status")
	}
	switch model.State {
	case "idle", "busy", "starting", "restarting", "dead":
	default:
		ev.Error = "service_kernel_unknown_state"
		return "", errors.New("unknown service kernel state")
	}
	ev.Detail, _ = colabOneKernelActivityDetail(raw, p.now())
	ev.OK = true
	return model.State, nil
}

func (p *ColabOneProvider) logColabOneServiceEvent(endpoint, event string, ok bool) {
	if p.outboundRPCLogFn == nil {
		return
	}
	detail, _ := json.Marshal(map[string]string{"event": event, "role": "service"})
	p.outboundRPCLogFn(ColabOneOutboundRPCEvent{Component: "service_kernel", Protocol: "jupyter", Method: "OBSERVE", Path: "/service-supervisor", Endpoint: endpoint, OK: ok, Detail: string(detail)})
}

func (p *ColabOneProvider) closeColabOneServiceKernels(endpoint string) {
	p.serviceMu.Lock()
	var slots []*ColabOneServiceKernel
	for ep, slot := range p.serviceKernels {
		if endpoint == "" || endpoint == ep {
			slot.clearing.Store(true)
			slot.cancel()
			slots = append(slots, slot)
			delete(p.serviceKernels, ep)
		}
	}
	p.serviceMu.Unlock()
	for _, slot := range slots {
		if rt := slot.getRuntime(); rt != nil {
			rt.Abort()
		}
	}
	for _, slot := range slots {
		slot.mu.Lock()
		p.closeKernelSlotLocked(&slot.kernelSlot)
		slot.mu.Unlock()
	}
}
