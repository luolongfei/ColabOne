package provider

import (
	"context"
	"fmt"
	"testing"
	"time"
)

func TestColabOneAllocationRetryDistinguishesTimeout(t *testing.T) {
	for _, tc := range []struct {
		name string
		err  error
		kind string
	}{
		{"deadline", fmt.Errorf("assign: %w", context.DeadlineExceeded), "timeout"},
		{"read_timeout", fakeTimeoutErr{msg: "waiting for response"}, "timeout"},
		{"proxy_read_timeout", &AssignProxyError{Kind: "read_timeout", Message: "waiting for response"}, "timeout"},
		{"network", fakeNetErr{msg: "connection reset"}, "network"},
		{"capacity", &ColabRequestError{StatusCode: 503}, "capacity"},
		{"server_busy", &ColabRequestError{StatusCode: 504}, "server_busy"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			client := &fakeColabClient{postAssign: func(context.Context, string, string, string, string, string) (*Assignment, error) {
				calls++
				if calls == 1 {
					return nil, tc.err
				}
				return &Assignment{Endpoint: "gpu-retry-ok", RuntimeProxyInfo: makeProxyInfo("gpu-retry-ok")}, nil
			}}
			p := NewColabOneProvider(ColabOneProviderConfig{
				Vault:             newMemoryVault(),
				ClientFactory:     func(string) (ColabClient, error) { return client, nil },
				AssignRetryDelays: []time.Duration{time.Millisecond},
			})
			defer p.Close()
			var states []map[string]any
			sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{
				OnRetryState: func(info map[string]any) { states = append(states, cloneMap(info)) },
			})
			if err != nil || sess == nil || calls != 2 {
				t.Fatalf("retry failed: session=%v calls=%d error=%v", sess, calls, err)
			}
			waiting, retrying := false, false
			for _, state := range states {
				if boolVal(state["waiting_retry"]) {
					waiting = true
					if state["retry_kind"] != tc.kind {
						t.Fatalf("waiting classification: %v", state)
					}
				}
				if intVal(state["attempt"]) == 2 {
					retrying = true
					if state["retry_kind"] != tc.kind {
						t.Fatalf("retry classification: %v", state)
					}
				}
			}
			if !waiting || !retrying {
				t.Fatalf("missing retry states: %v", states)
			}
		})
	}
}
