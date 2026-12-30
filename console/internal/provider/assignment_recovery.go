package provider

import (
	"context"
	"encoding/json"
	"strings"
	"time"
)

// Supervised runtimes may still have useful pending executions when a listing
// briefly omits them. Check the existing control channel and a second listing
// before dropping ownership. This never allocates or reconnects a kernel.
func (p *ColabOneProvider) confirmColabOneMissingAssignment(ctx context.Context, client ColabClient, session *ColabOneSessionState, heldSlot *kernelSlot) (*ListedAssignment, bool, error) {
	probeCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	stop := p.cancelOnClose(cancel)
	defer stop()
	probe := p.colabOneExistingControlProbe(probeCtx, session.Endpoint, heldSlot)
	if probe == "alive" || probe == "in_flight" {
		p.logColabOneAssignmentObservation(session.Endpoint, "missing_but_control_"+probe, 0, false)
		return nil, false, nil
	}
	if ctx.Err() != nil {
		return nil, false, ctx.Err()
	}
	if p.closed.Load() {
		return nil, false, ErrProviderClosed
	}
	// The status endpoint is a fallback for a restarted desktop without a
	// connected control channel. A 200 response still proves the VM is reachable.
	if session.ServiceKernelID != "" {
		statusCtx, statusCancel := context.WithTimeout(ctx, 3*time.Second)
		stopStatus := p.cancelOnClose(statusCancel)
		state, err := p.colabOneServiceKernelState(statusCtx, session)
		stopStatus()
		statusCancel()
		if err == nil && state != "missing" {
			p.logColabOneAssignmentObservation(session.Endpoint, "missing_but_kernel_reachable", 0, false)
			return nil, false, nil
		}
	}
	if ctx.Err() != nil {
		return nil, false, ctx.Err()
	}
	if p.closed.Load() {
		return nil, false, ErrProviderClosed
	}
	confirmCtx, confirmCancel := context.WithTimeout(ctx, 10*time.Second)
	defer confirmCancel()
	stopConfirm := p.cancelOnClose(confirmCancel)
	defer stopConfirm()
	assignments, err := client.ListAssignments(confirmCtx)
	if err != nil {
		p.logColabOneAssignmentObservation(session.Endpoint, "confirmation_failed", 0, false)
		return nil, false, err
	}
	if matched := matchListedAssignmentForSession(assignments, session); matched != nil {
		p.logColabOneAssignmentObservation(session.Endpoint, "reappeared", len(assignments), true)
		return matched, false, nil
	}
	if session.RuntimeName != "" {
		rt, exists, pubErr := p.publicRuntimeExists(confirmCtx, client, session.RuntimeName)
		if pubErr != nil {
			p.logColabOneAssignmentObservation(session.Endpoint, "confirmation_failed", len(assignments), false)
			return nil, false, pubErr
		}
		if exists {
			var proxyInfo *RuntimeProxyInfo
			if rt.RuntimeProxyInfo != nil && strings.TrimSpace(rt.RuntimeProxyInfo.URL) != "" && strings.TrimSpace(rt.RuntimeProxyInfo.Token) != "" {
				proxyInfo = rt.RuntimeProxyInfo
			}
			p.logColabOneAssignmentObservation(session.Endpoint, "reappeared", len(assignments), true)
			return &ListedAssignment{
				Endpoint:         session.Endpoint,
				RuntimeName:      rt.RuntimeName,
				Variant:          rt.Variant,
				Accelerator:      rt.Accelerator,
				MachineShape:     rt.MachineShape,
				RuntimeProxyInfo: proxyInfo,
			}, false, nil
		}
	}
	p.logColabOneAssignmentObservation(session.Endpoint, "absence_confirmed_control_"+probe, len(assignments), false)
	return nil, true, nil
}

func (p *ColabOneProvider) colabOneExistingControlProbe(ctx context.Context, endpoint string, heldSlot *kernelSlot) string {
	slot := heldSlot
	if slot == nil {
		p.kernelMu.Lock()
		slot = p.kernels[endpoint]
		p.kernelMu.Unlock()
		if slot == nil {
			return "unavailable"
		}
		if !slot.mu.TryLock() {
			return "in_flight"
		}
		defer slot.mu.Unlock()
	}
	if slot.clearing.Load() || slot.evicted || p.closed.Load() {
		return "unavailable"
	}
	rt := slot.getRuntime()
	if rt == nil {
		return "unavailable"
	}
	connected, ok := rt.(interface{ IsConnected() bool })
	if !ok || !connected.IsConnected() {
		return "unavailable"
	}
	if _, err := rt.ExecuteCode(ctx, "pass", ExecuteOptions{Timeout: 5 * time.Second}); err != nil {
		p.logColabOneAssignmentObservation(endpoint, "control_probe_failed", 0, false)
		return "unresponsive"
	}
	return "alive"
}

func (p *ColabOneProvider) logColabOneAssignmentObservation(endpoint, event string, count int, present bool) {
	if p.outboundRPCLogFn == nil {
		return
	}
	detail, _ := json.Marshal(map[string]any{"event": event, "assignment_count": count, "endpoint_present": present})
	p.outboundRPCLogFn(ColabOneOutboundRPCEvent{Component: "assignment_recovery", Protocol: "colab", Method: "OBSERVE", Path: "/assignments/reconcile", Endpoint: endpoint, OK: present || event == "missing_but_control_alive" || event == "missing_but_kernel_reachable", Detail: string(detail)})
}
