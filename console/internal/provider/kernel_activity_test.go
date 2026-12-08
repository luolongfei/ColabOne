package provider

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestColabOneKernelActivityWhitelistsServerState(t *testing.T) {
	now := time.Date(2026, 12, 6, 12, 0, 0, 0, time.UTC)
	for _, state := range []string{"idle", "busy", "starting", "restarting", "dead"} {
		raw := `{"execution_state":"` + state + `","connections":2,"last_activity":"2026-12-06T11:59:55Z","name":"private-prompt","token":"secret-token","arbitrary":"secret"}`
		detail, err := colabOneKernelActivityDetail([]byte(raw), now)
		if err != nil {
			t.Fatal(err)
		}
		var got map[string]any
		if json.Unmarshal([]byte(detail), &got) != nil || got["execution_state"] != state || got["connections"] != float64(2) || got["activity_age_ms"] != float64(5000) || got["before_probe"] != true {
			t.Fatalf("unexpected state sample: %s", detail)
		}
		if len(detail) > 320 || strings.Contains(detail, "secret") || strings.Contains(detail, "private") {
			t.Fatalf("unsafe or oversized sample: %s", detail)
		}
	}
	for _, raw := range []string{`null`, `{}`, `[]`, `not-json`, `{"execution_state":"secret-token","connections":-1,"last_activity":"private"}`} {
		if detail, err := colabOneKernelActivityDetail([]byte(raw), now); err == nil || detail != "" {
			t.Fatalf("invalid response accepted: %s", detail)
		}
	}
	detail, err := colabOneKernelActivityDetail([]byte(`{"last_activity":"2026-12-06T12:00:01Z"}`), now)
	if err != nil || !strings.Contains(detail, `"activity_age_ms":-1000`) {
		t.Fatalf("clock skew was hidden: %s, %v", detail, err)
	}
}

func TestColabOneHeartbeatSamplesBeforeExecutionAndIgnoresDiagnosticFailure(t *testing.T) {
	for _, tc := range []struct {
		name   string
		status int
		body   string
		ok     bool
	}{
		{"busy", 200, `{"execution_state":"busy","connections":1}`, true},
		{"missing_kernel", 404, "secret-server-error", false},
		{"invalid_json", 200, "secret-server-error", false},
		{"oversized", 200, strings.Repeat("x", 16385), false},
		{"redirect", 302, "", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var calls, executions atomic.Int32
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				calls.Add(1)
				if executions.Load() != 0 || r.Method != "GET" || r.URL.Path != "/api/kernels/kernel-id" {
					t.Errorf("sample order or path is wrong: %s %s", r.Method, r.URL.Path)
				}
				if r.Header.Get("X-Colab-Runtime-Proxy-Token") != "secret-token" || r.Header.Get("X-Colab-Client-Agent") != "colab-cli" {
					t.Error("missing authenticated proxy headers")
				}
				if tc.status == 302 {
					w.Header().Set("Location", "/must-not-follow")
				}
				w.WriteHeader(tc.status)
				_, _ = io.WriteString(w, tc.body)
			}))
			defer srv.Close()
			exp := time.Now().Add(time.Hour)
			client := &fakeColabClient{listFn: func(context.Context) ([]ListedAssignment, error) {
				return []ListedAssignment{{Endpoint: "ep-activity", RuntimeProxyInfo: &RuntimeProxyInfo{URL: srv.URL, Token: "secret-token", ExpiresAt: exp}}}, nil
			}}
			var events []ColabOneOutboundRPCEvent
			p := NewColabOneProvider(ColabOneProviderConfig{
				Vault: newMemoryVault(), HTTPClient: srv.Client(),
				ClientFactory: func(string) (ColabClient, error) { return client, nil },
				KernelFactory: func(opts KernelOptions) KernelClient {
					k := newFakeKernel(opts)
					k.executeFn = func(context.Context, string, ExecuteOptions) ([]KernelOutput, error) {
						executions.Add(1)
						return nil, nil
					}
					return k
				},
				OutboundRPCLog: func(ev ColabOneOutboundRPCEvent) { events = append(events, ev) },
			})
			defer p.Close()
			if err := p.SaveSession(&ColabOneSessionState{Endpoint: "ep-activity", KernelID: "kernel-id", URL: srv.URL, Token: "secret-token", TokenExpiresAt: &exp}, true); err != nil {
				t.Fatal(err)
			}
			if err := p.Heartbeat(context.Background(), "ep-activity"); err != nil {
				t.Fatalf("diagnostic blocked health check: %v", err)
			}
			if calls.Load() != 1 || executions.Load() != 1 || len(client.keepAlives) != 0 || len(client.unassigned) != 0 {
				t.Fatalf("unexpected side effects: requests=%d executions=%d", calls.Load(), executions.Load())
			}
			if len(events) != 1 || events[0].Component != "jupyter_activity" || events[0].Protocol != "http" || events[0].OK != tc.ok || events[0].StatusCode != tc.status {
				t.Fatalf("missing diagnostic result: %+v", events)
			}
			if strings.Contains(events[0].Detail+events[0].Error, "secret") {
				t.Fatal("raw response leaked into diagnostics")
			}
			if s, _ := p.Session(context.Background(), false, "ep-activity", false); s == nil {
				t.Fatal("diagnostic failure cleared an owned session")
			}
		})
	}
}

func TestColabOneKernelActivityShutdownCancelsBodyRead(t *testing.T) {
	started := make(chan struct{})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		w.(http.Flusher).Flush()
		close(started)
		<-r.Context().Done()
	}))
	defer srv.Close()
	events := make(chan ColabOneOutboundRPCEvent, 1)
	p := NewColabOneProvider(ColabOneProviderConfig{
		HTTPClient: srv.Client(), OutboundRPCLog: func(ev ColabOneOutboundRPCEvent) { events <- ev },
	})
	defer p.Close()
	done := make(chan struct{})
	go func() {
		defer close(done)
		p.logColabOneKernelActivity(context.Background(), &ColabOneSessionState{Endpoint: "ep", KernelID: "kid", URL: srv.URL})
	}()
	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("diagnostic request did not start")
	}
	p.Close()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("provider shutdown did not cancel diagnostic body read")
	}
	if ev := <-events; ev.OK || ev.Error == "" {
		t.Fatalf("cancelled diagnostic reported success: %+v", ev)
	}
}
