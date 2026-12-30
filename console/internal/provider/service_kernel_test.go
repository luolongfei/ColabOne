package provider

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

type colabOneTestServiceKernel struct {
	*fakeKernel
	connected atomic.Bool
}

func (k *colabOneTestServiceKernel) Start(ctx context.Context) error {
	if err := k.fakeKernel.Start(ctx); err != nil {
		return err
	}
	k.connected.Store(true)
	return nil
}
func (k *colabOneTestServiceKernel) Abort()            { k.connected.Store(false); k.fakeKernel.Abort() }
func (k *colabOneTestServiceKernel) IsConnected() bool { return k.connected.Load() }

func TestColabOneServiceKernelRunsIndependentlyAndReattachesAfterDesktopRestart(t *testing.T) {
	vault := newMemoryVault()
	var state atomic.Value
	state.Store("idle")
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/kernels/service-kid" {
			t.Errorf("unexpected path %s", r.URL.Path)
		}
		fmt.Fprintf(w, `{"execution_state":%q}`, state.Load().(string))
	}))
	defer srv.Close()
	var executions, serviceConnections, controlExecutions atomic.Int32
	var mu sync.Mutex
	var kernels []*colabOneTestServiceKernel
	makeProvider := func() *ColabOneProvider {
		return NewColabOneProvider(ColabOneProviderConfig{
			Vault: vault, HTTPClient: srv.Client(), Contents: &fakeContents{},
			KernelFactory: func(opts KernelOptions) KernelClient {
				if opts.SessionName != "colabone-service" {
					k := newFakeKernel(opts)
					k.executeFn = func(context.Context, string, ExecuteOptions) ([]KernelOutput, error) {
						controlExecutions.Add(1)
						return []KernelOutput{{Text: `COLABONE_RPC={"ok":true,"value":{"state":"ready"}}`}}, nil
					}
					return k
				}
				serviceConnections.Add(1)
				k := &colabOneTestServiceKernel{fakeKernel: newFakeKernel(opts)}
				k.kernelID, k.sessionID = "service-kid", "service-sid"
				k.executeFn = func(ctx context.Context, code string, opts ExecuteOptions) ([]KernelOutput, error) {
					executions.Add(1)
					if opts.Timeout != 0 {
						t.Errorf("supervisor has finite execution timeout: %s", opts.Timeout)
					}
					if _, ok := ctx.Deadline(); ok {
						t.Error("supervisor inherits startup deadline")
					}
					if !strings.Contains(code, "supervise_colabone_service") || strings.Contains(code, "vm_boot") {
						t.Error("recovery replays service boot")
					}
					state.Store("busy")
					opts.OutputHook(KernelOutput{OutputType: "stream", Name: "stdout", Text: "COLABONE_SER"})
					opts.OutputHook(KernelOutput{OutputType: "stream", Name: "stdout", Text: "VICE={\"event\":\"ready\"}\n"})
					select {
					case <-ctx.Done():
					case <-k.abortCh:
					}
					return nil, errors.New("disconnected")
				}
				mu.Lock()
				kernels = append(kernels, k)
				mu.Unlock()
				return k
			},
		})
	}
	p := makeProvider()
	defer p.Close()
	exp := time.Now().Add(time.Hour)
	if err := p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: srv.URL, Token: "token", TokenExpiresAt: &exp, KernelID: "control-kid", SessionID: "control-sid", ServiceSupervision: true}, true); err != nil {
		t.Fatal(err)
	}
	if err := p.SaveRemote(map[string]any{"endpoint": "ep", "deadline": 123456, "start_balance": 200}, true); err != nil {
		t.Fatal(err)
	}
	if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
		t.Fatal(err)
	}
	s, _ := p.Session(context.Background(), false, "ep", false)
	if s.ServiceKernelID != "service-kid" || s.KernelID != "control-kid" || s.ServiceSessionID != "service-sid" {
		t.Fatalf("mixed kernel identities: %#v", s)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	if _, err := p.RPC(ctx, "GET", "status", nil, "ep", time.Second); err != nil {
		t.Fatalf("control blocked by service: %v", err)
	}
	if controlExecutions.Load() != 1 {
		t.Fatal("control request did not execute")
	}
	var wg sync.WaitGroup
	for i := 0; i < 6; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if executions.Load() != 1 {
		t.Fatal("duplicate supervisor executions")
	}
	// A token update must not restart a connected kernel or its execution.
	s.Token = "rotated-token"
	if err := p.SaveSession(s, false); err != nil {
		t.Fatal(err)
	}
	if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
		t.Fatal(err)
	}
	if serviceConnections.Load() != 1 {
		t.Fatal("token rotation restarted service channel")
	}
	// A real channel failure reconnects to the same busy kernel without replay.
	mu.Lock()
	first := kernels[0]
	mu.Unlock()
	first.Abort()
	if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
		t.Fatal(err)
	}
	if executions.Load() != 1 || serviceConnections.Load() != 2 {
		t.Fatal("disconnect recovery replayed execution")
	}
	p.Close()
	p2 := makeProvider()
	defer p2.Close()
	if err := p2.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
		t.Fatal(err)
	}
	if executions.Load() != 1 || serviceConnections.Load() != 3 {
		t.Fatal("desktop restart replayed execution")
	}
	remote := p2.RemoteInfo("ep")
	if intVal(remote["deadline"]) != 123456 || intVal(remote["start_balance"]) != 200 {
		t.Fatal("reconnect changed budget")
	}
	if err := p2.Clear("ep"); err != nil {
		t.Fatal(err)
	}
	mu.Lock()
	defer mu.Unlock()
	for _, k := range kernels {
		k.mu.Lock()
		for _, shutdown := range k.stopCalls {
			if shutdown {
				t.Error("disconnect deleted remote kernel")
			}
		}
		k.mu.Unlock()
	}
}

func TestColabOneServiceKernelHTTPRecoveryDoesNotMistakeAuthForMissingKernel(t *testing.T) {
	for _, status := range []int{401, 403, 404, 503} {
		t.Run(fmt.Sprint(status), func(t *testing.T) {
			var creates, executions, refreshes atomic.Int32
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if (status == 401 || status == 403) && r.Header.Get("X-Colab-Runtime-Proxy-Token") == "fresh" {
					fmt.Fprint(w, `{"execution_state":"busy"}`)
					return
				}
				w.WriteHeader(status)
			}))
			defer srv.Close()
			client := &fakeColabClient{listFn: func(context.Context) ([]ListedAssignment, error) {
				refreshes.Add(1)
				return []ListedAssignment{{Endpoint: "ep", RuntimeProxyInfo: &RuntimeProxyInfo{URL: srv.URL, Token: "fresh", ExpiresAt: time.Now().Add(time.Hour)}}}, nil
			}}
			p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), HTTPClient: srv.Client(), ClientFactory: func(string) (ColabClient, error) { return client, nil },
				KernelFactory: func(opts KernelOptions) KernelClient {
					creates.Add(1)
					if status == 404 && opts.KernelID != "" {
						t.Error("missing kernel was not replaced")
					}
					if status != 404 && opts.KernelID != "old-kid" {
						t.Error("auth recovery lost kernel identity")
					}
					k := &colabOneTestServiceKernel{fakeKernel: newFakeKernel(opts)}
					if k.kernelID == "" {
						k.kernelID = "replacement-kid"
					}
					k.sessionID = "service-sid"
					k.executeFn = func(ctx context.Context, _ string, opts ExecuteOptions) ([]KernelOutput, error) {
						executions.Add(1)
						opts.OutputHook(KernelOutput{OutputType: "stream", Text: "COLABONE_SERVICE={\"event\":\"ready\"}\n"})
						<-ctx.Done()
						return nil, ctx.Err()
					}
					return k
				}})
			defer p.Close()
			_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: srv.URL, Token: "old", KernelID: "control", ServiceKernelID: "old-kid", ServiceSupervision: true}, true)
			err := p.ensureColabOneServiceKernel(context.Background(), "ep")
			if status == 503 {
				if err == nil || creates.Load() != 0 {
					t.Fatal("transient HTTP error replaced kernel")
				}
			} else if err != nil {
				t.Fatal(err)
			}
			if status == 404 && executions.Load() != 1 {
				t.Fatal("missing supervisor was not restored")
			}
			if (status == 401 || status == 403) && (refreshes.Load() != 1 || executions.Load() != 0) {
				t.Fatal("auth refresh replayed execution")
			}
			s, _ := p.Session(context.Background(), false, "ep", false)
			if s == nil || s.KernelID != "control" || len(client.unassigned) != 0 {
				t.Fatal("service recovery released VM or changed control kernel")
			}
		})
	}
}

func TestColabOneServiceKernelClearDuringConnectDoesNotResurrectSession(t *testing.T) {
	started := make(chan struct{})
	p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), KernelFactory: func(opts KernelOptions) KernelClient {
		k := &colabOneTestServiceKernel{fakeKernel: newFakeKernel(opts)}
		k.startFn = func(ctx context.Context) error {
			close(started)
			<-ctx.Done()
			opts.OnKernelStarted("late-kid")
			return ctx.Err()
		}
		return k
	}})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: "http://unused.invalid", ServiceSupervision: true}, true)
	done := make(chan error, 1)
	go func() { done <- p.ensureColabOneServiceKernel(context.Background(), "ep") }()
	select {
	case <-started:
	case <-time.After(time.Second):
		t.Fatal("connect did not start")
	}
	if err := p.Clear("ep"); err != nil {
		t.Fatal(err)
	}
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("clear blocked behind service connect")
	}
	s, _ := p.Session(context.Background(), false, "ep", false)
	if s != nil {
		t.Fatal("late callback restored released session")
	}
}

func TestColabOneSessionPreservesBothKernelRoles(t *testing.T) {
	var session ColabOneSessionState
	if err := json.Unmarshal([]byte(`{"endpoint":"ep","kernel_id":"control","session_id":"ctrl-sid","service_kernel_id":"service","service_session_id":"srv-sid","service_supervision":true}`), &session); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(session.clone())
	if session.KernelID != "control" || session.ServiceKernelID != "service" || !strings.Contains(string(raw), `"service_supervision":true`) {
		t.Fatal("lost service identity on vault roundtrip")
	}
	if err := json.Unmarshal([]byte(`{"endpoint":"legacy","kernel_id":"control"}`), &session); err != nil {
		t.Fatal(err)
	}
	if session.ServiceSupervision || session.ServiceKernelID != "" {
		t.Fatal("legacy session inherited service state")
	}
}

func TestColabOneServiceKernelAdoptsSurvivingOwnerAndOnlyDeletesDuplicate(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/kernels/owner-kid" {
			t.Errorf("unexpected kernel lookup: %s", r.URL.Path)
		}
		fmt.Fprint(w, `{"execution_state":"busy"}`)
	}))
	defer srv.Close()
	var duplicate *fakeKernel
	var executions atomic.Int32
	p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), HTTPClient: srv.Client(), KernelFactory: func(opts KernelOptions) KernelClient {
		k := newFakeKernel(opts)
		if opts.KernelID == "" {
			k.kernelID, k.sessionID = "duplicate-kid", "duplicate-sid"
			duplicate = k
		} else if opts.KernelID != "owner-kid" || opts.SessionID != "owner-sid" {
			t.Error("did not adopt surviving owner")
		}
		k.executeFn = func(_ context.Context, _ string, opts ExecuteOptions) ([]KernelOutput, error) {
			executions.Add(1)
			opts.OutputHook(KernelOutput{OutputType: "stream", Text: "COLABONE_SERVICE={\"event\":\"owner\",\"kernel_id\":\"owner-kid\",\"session_id\":\"owner-sid\"}\n"})
			return nil, nil
		}
		return k
	}})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: srv.URL, KernelID: "control-kid", ServiceSupervision: true}, true)
	if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
		t.Fatal(err)
	}
	s, _ := p.Session(context.Background(), false, "ep", false)
	if s.ServiceKernelID != "owner-kid" || s.KernelID != "control-kid" {
		t.Fatal("owner recovery changed wrong identity")
	}
	duplicate.mu.Lock()
	deleted := len(duplicate.stopCalls) == 1 && duplicate.stopCalls[0]
	duplicate.mu.Unlock()
	if !deleted {
		t.Fatal("completed duplicate kernel was not deleted")
	}
	if err := p.ensureColabOneServiceKernel(context.Background(), "ep"); err != nil {
		t.Fatal(err)
	}
	if executions.Load() != 1 {
		t.Fatal("surviving supervisor was executed again")
	}
}

func TestColabOneServiceKernelAuthRefreshCanClearVanishedAssignment(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusUnauthorized) }))
	defer srv.Close()
	client := &fakeColabClient{listFn: func(context.Context) ([]ListedAssignment, error) { return nil, nil }}
	p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault(), HTTPClient: srv.Client(), ClientFactory: func(string) (ColabClient, error) { return client, nil }})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep", URL: srv.URL, ServiceKernelID: "kid", ServiceSupervision: true}, true)
	done := make(chan error, 1)
	go func() { done <- p.ensureColabOneServiceKernel(context.Background(), "ep") }()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("assignment refresh deadlocked while clearing service slot")
	}
	if len(p.ManagedEndpoints()) != 0 || len(client.unassigned) != 0 {
		t.Fatal("vanished assignment was resurrected or unassigned")
	}
}

func TestColabOneStartServiceSupervisionAndCancelHandshake(t *testing.T) {
	for _, cancelHandshake := range []bool{false, true} {
		t.Run(fmt.Sprint(cancelHandshake), func(t *testing.T) {
			srv := makeReadyServer(t, nil)
			var allocated atomic.Bool
			client := &fakeColabClient{postAssign: func(context.Context, string, string, string, string, string) (*Assignment, error) {
				allocated.Store(true)
				return &Assignment{Endpoint: "ep", RuntimeProxyInfo: &RuntimeProxyInfo{URL: srv.URL, Token: "token", TokenExpiresInSeconds: 3600}}, nil
			}}
			client.listFn = func(context.Context) ([]ListedAssignment, error) {
				if allocated.Load() {
					return []ListedAssignment{{Endpoint: "ep"}}, nil
				}
				return nil, nil
			}
			client.unassignFn = func(context.Context, string) error { allocated.Store(false); return nil }
			cancelCh := make(chan struct{})
			var supervisionStarted atomic.Bool
			exited := make(chan struct{})
			p := NewColabOneProvider(ColabOneProviderConfig{
				Vault: newMemoryVault(), ClientFactory: func(string) (ColabClient, error) { return client, nil },
				Contents: &fakeContents{}, Bundler: &fakeBundler{bootScript: "# boot"},
				ReleasePollInterval: time.Millisecond, SleepFn: func(context.Context, time.Duration) error { return nil },
				KernelFactory: func(opts KernelOptions) KernelClient {
					k := newFakeKernel(opts)
					if opts.SessionName == "colabone-service" {
						k.kernelID, k.sessionID = "service-kid", "service-sid"
						k.executeFn = func(ctx context.Context, _ string, opts ExecuteOptions) ([]KernelOutput, error) {
							defer close(exited)
							supervisionStarted.Store(true)
							if cancelHandshake {
								close(cancelCh)
							} else {
								opts.OutputHook(KernelOutput{OutputType: "stream", Text: "COLABONE_SERVICE={\"event\":\"ready\"}\n"})
							}
							select {
							case <-ctx.Done():
							case <-k.abortCh:
							}
							return nil, context.Canceled
						}
					} else {
						k.executeFn = func(context.Context, string, ExecuteOptions) ([]KernelOutput, error) {
							return []KernelOutput{{OutputType: "stream", Text: "COLABONE_SERVICE_SUPERVISION=1\nCOLABONE_READY=1\n"}}, nil
						}
					}
					return k
				},
			})
			defer p.Close()
			_, err := p.Start(context.Background(), "T4", nil, StartOptions{CancelCh: cancelCh})
			if !supervisionStarted.Load() {
				t.Fatal("new runtime never started service supervision")
			}
			if cancelHandshake {
				if !errors.Is(err, ErrStartCancelled) || len(p.ManagedEndpoints()) != 0 || len(client.unassigned) != 1 {
					t.Fatalf("cancel failed to roll back startup: %v", err)
				}
			} else {
				if err != nil {
					t.Fatal(err)
				}
				select {
				case <-exited:
					t.Fatal("startup return cancelled long-lived supervision")
				default:
				}
			}
			p.Close()
			select {
			case <-exited:
			case <-time.After(time.Second):
				t.Fatal("supervision execution leaked after close")
			}
		})
	}
}

func TestColabOneServiceSupervisorDiscardOutputsAndLongChunkBeforeMarker(t *testing.T) {
	vault := newMemoryVault()
	var sawDiscard atomic.Bool
	p := NewColabOneProvider(ColabOneProviderConfig{
		Vault:    vault,
		Contents: &fakeContents{},
		KernelFactory: func(opts KernelOptions) KernelClient {
			k := &colabOneTestServiceKernel{fakeKernel: newFakeKernel(opts)}
			k.kernelID, k.sessionID = "svc-kid-long", "svc-sid-long"
			k.executeFn = func(ctx context.Context, code string, eo ExecuteOptions) ([]KernelOutput, error) {
				sawDiscard.Store(eo.DiscardOutputs)
				if eo.OutputHook != nil {
					// Send >8 KiB of noise plus the ready marker in a SINGLE chunk.
					chunk := strings.Repeat("x", 12000) + "\nCOLABONE_SERVICE={\"event\":\"ready\",\"pid\":42,\"port\":7860}\n"
					eo.OutputHook(KernelOutput{OutputType: "stream", Name: "stdout", Text: chunk})
				}
				<-ctx.Done()
				return nil, ctx.Err()
			}
			return k
		},
	})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep-long", URL: "http://local.invalid", ServiceSupervision: true}, true)

	if err := p.ensureColabOneServiceKernel(context.Background(), "ep-long"); err != nil {
		t.Fatalf("ensureColabOneServiceKernel failed on >8KiB chunk with ready marker: %v", err)
	}
	if !sawDiscard.Load() {
		t.Fatal("expected runColabOneServiceSupervisor to set DiscardOutputs=true")
	}
}

func TestColabOneServiceKernelReplacementAfter404GetsFullCreateTimeout(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNotFound)
	}))
	defer srv.Close()

	var observedTTL time.Duration
	p := NewColabOneProvider(ColabOneProviderConfig{
		Vault:      newMemoryVault(),
		HTTPClient: srv.Client(),
		KernelFactory: func(opts KernelOptions) KernelClient {
			k := newFakeKernel(opts)
			k.startFn = func(ctx context.Context) error {
				deadline, ok := ctx.Deadline()
				if !ok {
					t.Error("expected connect deadline on replacement service kernel Start")
					return errors.New("missing deadline")
				}
				observedTTL = time.Until(deadline)
				return errors.New("simulated replacement start error")
			}
			return k
		},
	})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{
		Endpoint:           "ep-404",
		URL:                srv.URL,
		ServiceKernelID:    "gone-kid",
		ServiceSessionID:   "gone-sid",
		ServiceSupervision: true,
	}, true)

	if err := p.ensureColabOneServiceKernel(context.Background(), "ep-404"); err == nil {
		t.Fatal("expected simulated start error")
	}
	if observedTTL < 50*time.Second || observedTTL > 61*time.Second {
		t.Fatalf("expected full ~60s connect timeout after 404 eviction, got %v", observedTTL)
	}
}

func TestColabOneServiceKernelOwnerTimeoutAbortsAndStopsDuplicate(t *testing.T) {
	var dupKernel *colabOneTestServiceKernel
	var stopTrueCalled atomic.Bool
	p := NewColabOneProvider(ColabOneProviderConfig{
		Vault:    newMemoryVault(),
		Contents: &fakeContents{},
		KernelFactory: func(opts KernelOptions) KernelClient {
			k := &colabOneTestServiceKernel{fakeKernel: newFakeKernel(opts)}
			k.kernelID, k.sessionID = "dup-kid", "dup-sid"
			k.executeFn = func(ctx context.Context, code string, eo ExecuteOptions) ([]KernelOutput, error) {
				if eo.OutputHook != nil {
					eo.OutputHook(KernelOutput{
						OutputType: "stream",
						Name:       "stdout",
						Text:       "COLABONE_SERVICE={\"event\":\"owner\",\"kernel_id\":\"existing-owner-kid\",\"session_id\":\"existing-owner-sid\",\"pid\":99}\n",
					})
				}
				// Hang until aborted so wait on <-run.done hits connectCtx deadline.
				<-ctx.Done()
				return nil, ctx.Err()
			}
			k.stopFn = func(shutdown bool) {
				if shutdown {
					stopTrueCalled.Store(true)
				}
			}
			dupKernel = k
			return k
		},
	})
	defer p.Close()
	_ = p.SaveSession(&ColabOneSessionState{Endpoint: "ep-owner-to", URL: "http://local.invalid", ServiceSupervision: true}, true)

	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Millisecond)
	defer cancel()
	err := p.ensureColabOneServiceKernel(ctx, "ep-owner-to")
	if err == nil {
		t.Fatal("expected timeout error while waiting for duplicate owner kernel exit")
	}
	if dupKernel == nil || !dupKernel.aborted.Load() {
		t.Fatal("expected duplicate kernel Abort() to be called on owner wait timeout")
	}
	if !stopTrueCalled.Load() {
		t.Fatal("expected duplicate kernel Stop(..., true) to be called on owner wait timeout")
	}
	slot, _ := p.serviceKernelSlot("ep-owner-to")
	slot.mu.Lock()
	clearedKey := slot.key == (kernelKey{})
	clearedRT := slot.getRuntime() == nil
	slot.mu.Unlock()
	if !clearedKey || !clearedRT {
		t.Fatalf("expected slot.key and runtime cleared after owner wait timeout, clearedKey=%v clearedRT=%v", clearedKey, clearedRT)
	}
}
