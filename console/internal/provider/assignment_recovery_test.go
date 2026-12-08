package provider

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

type colabOneProbeTransport func(*http.Request) (*http.Response, error)

func (f colabOneProbeTransport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestColabOneHeartbeatDoesNotReportServiceProbeFailureAsControlDisconnect(t *testing.T) {
	for _, timeout := range []bool{false, true} {
		t.Run(fmt.Sprint(timeout), func(t *testing.T) {
			var controlCalls, serviceProbes atomic.Int32
			var deferred atomic.Bool
			httpClient := &http.Client{Transport: colabOneProbeTransport(func(r *http.Request) (*http.Response, error) {
				if strings.Contains(r.URL.Path, "service-kid") {
					serviceProbes.Add(1)
					deadline, ok := r.Context().Deadline()
					if !ok || time.Until(deadline) > 4*time.Second {
						t.Error("maintenance probe can stall control monitoring for too long")
					}
					if timeout {
						return nil, context.DeadlineExceeded
					}
					return &http.Response{StatusCode: 503, Body: http.NoBody, Header: make(http.Header)}, nil
				}
				return nil, context.DeadlineExceeded // Optional control-state diagnostics also fail.
			})}
			expires := time.Now().Add(time.Hour)
			client := &fakeColabClient{listFn: func(context.Context) ([]ListedAssignment, error) {
				return []ListedAssignment{{Endpoint: "ep"}}, nil
			}}
			p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), HTTPClient: httpClient,
				ClientFactory: func(string) (ColabClient, error) { return client, nil },
				KernelFactory: func(opts KernelOptions) KernelClient {
					if opts.SessionName == "colabone-service" {
						t.Error("failed status query must not create a service kernel")
					}
					k := newFakeKernel(opts)
					k.executeFn = func(context.Context, string, ExecuteOptions) ([]KernelOutput, error) {
						controlCalls.Add(1)
						return []KernelOutput{{Text: `COLABONE_RPC={"ok":true,"value":{"state":"ready"}}`}}, nil
					}
					return k
				},
				OutboundRPCLog: func(ev ColabOneOutboundRPCEvent) {
					if ev.Component == "service_kernel" && strings.Contains(ev.Detail, "recovery_deferred") {
						deferred.Store(true)
					}
				},
			})
			defer p.Close()
			_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: "http://local.invalid", TokenExpiresAt: &expires, KernelID: "control-kid", ServiceKernelID: "service-kid", ServiceSupervision: true}, true)
			if err := p.Heartbeat(context.Background(), "ep"); err != nil {
				t.Fatalf("healthy control was reported disconnected: %v", err)
			}
			if controlCalls.Load() != 1 || serviceProbes.Load() != 1 || !deferred.Load() {
				t.Fatal("control or deferred-recovery diagnostic missing")
			}
			if _, err := p.RPC(context.Background(), "GET", "snapshot", nil, "ep", time.Second); err != nil {
				t.Fatal(err)
			}
			if len(p.ManagedEndpoints()) != 1 || len(client.unassigned) != 0 {
				t.Fatal("probe failure released or cleared a healthy runtime")
			}
		})
	}
}

func TestColabOneMissingAssignmentRequiresConfirmationAndPreservesLiveWork(t *testing.T) {
	for _, mode := range []string{"alive", "in_flight", "held_slot", "kernel_reachable", "reappeared", "confirmation_error", "gone"} {
		t.Run(mode, func(t *testing.T) {
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if mode == "kernel_reachable" {
					fmt.Fprint(w, `{"execution_state":"busy"}`)
					return
				}
				w.WriteHeader(http.StatusNotFound)
			}))
			defer srv.Close()
			var listings, probes atomic.Int32
			client := &fakeColabClient{listFn: func(context.Context) ([]ListedAssignment, error) {
				if listings.Add(1) == 1 {
					return nil, nil
				}
				if mode == "reappeared" {
					return []ListedAssignment{{Endpoint: "ep", RuntimeProxyInfo: &RuntimeProxyInfo{URL: srv.URL, Token: "fresh", ExpiresAt: time.Now().Add(time.Hour)}}}, nil
				}
				if mode == "confirmation_error" {
					return nil, errors.New("temporary list failure")
				}
				return nil, nil
			}}
			p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), HTTPClient: srv.Client(), ClientFactory: func(string) (ColabClient, error) { return client, nil }})
			defer p.Close()
			_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: srv.URL, Token: "old", KernelID: "control-kid", ServiceKernelID: "service-kid", ServiceSupervision: true}, true)
			_ = p.SaveRemote(map[string]any{"endpoint": "ep", "deadline": 123456, "start_balance": 200}, true)
			var held *kernelSlot
			var unlock func()
			if mode == "alive" || mode == "in_flight" || mode == "held_slot" {
				slot, _ := p.kernelSlot("ep")
				k := &colabOneTestServiceKernel{fakeKernel: newFakeKernel(KernelOptions{KernelID: "control-kid"})}
				k.connected.Store(true)
				k.executeFn = func(_ context.Context, code string, opts ExecuteOptions) ([]KernelOutput, error) {
					probes.Add(1)
					if code != "pass" || opts.Timeout <= 0 {
						t.Error("missing-assignment check replayed work or has no bound")
					}
					return nil, nil
				}
				slot.setRuntime(k)
				if mode != "alive" {
					slot.mu.Lock()
					unlock = slot.mu.Unlock
					if mode == "held_slot" {
						held = slot
					}
				}
			}
			ctx, cancel := context.WithTimeout(context.Background(), time.Second)
			defer cancel()
			s, err := p.session(ctx, true, "ep", true, held)
			if unlock != nil {
				unlock()
			}
			if mode == "confirmation_error" {
				if err == nil || len(p.ManagedEndpoints()) != 1 {
					t.Fatal("failed confirmation erased ownership")
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if mode == "gone" {
				if s != nil || listings.Load() != 2 || len(p.ManagedEndpoints()) != 0 {
					t.Fatal("confirmed disappearance was not cleared")
				}
			} else {
				if s == nil || s.KernelID != "control-kid" || s.ServiceKernelID != "service-kid" {
					t.Fatal("unconfirmed disappearance erased kernel identities")
				}
				if mode == "reappeared" && (s.Token != "fresh" || listings.Load() != 2) {
					t.Fatal("reappeared runtime did not rotate credentials")
				}
				if mode != "reappeared" && listings.Load() != 1 {
					t.Fatal("live work was ignored")
				}
				if intVal(p.RemoteInfo("ep")["deadline"]) != 123456 || intVal(p.RemoteInfo("ep")["start_balance"]) != 200 {
					t.Fatal("recovery changed release budget")
				}
			}
			if len(client.unassigned) != 0 {
				t.Fatal("read-only confirmation sent a release")
			}
			if (mode == "alive" || mode == "held_slot") && probes.Load() != 1 {
				t.Fatal("connected control was not checked")
			}
		})
	}
}

func TestColabOneNewServiceKernelHasEnoughTimeForColabCreation(t *testing.T) {
	p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), KernelFactory: func(opts KernelOptions) KernelClient {
		k := newFakeKernel(opts)
		k.startFn = func(ctx context.Context) error {
			deadline, ok := ctx.Deadline()
			if !ok || time.Until(deadline) < 55*time.Second || time.Until(deadline) > 60*time.Second {
				t.Error("initial creation still uses the short reconnection deadline")
			}
			return errors.New("offline simulated startup failure")
		}
		return k
	}})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: "http://local.invalid", ServiceSupervision: true}, true)
	if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err == nil {
		t.Fatal("startup failure was suppressed")
	}
}
