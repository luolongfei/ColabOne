package provider

import (
	"archive/zip"
	"bytes"
	"context"
	"errors"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/colabclient"
)

type fakePublicQuotaAuth struct {
	fakeAuth
	ensureFn     func(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string)
	invalidated  int
}

func (a *fakePublicQuotaAuth) EnsureColabPublicAPIQuotaProject(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string) {
	if a.ensureFn != nil {
		return a.ensureFn(ctx, onLog, forceRefresh)
	}
	return "colabone-drive-proj1", "cached"
}

func (a *fakePublicQuotaAuth) InvalidateColabPublicAPIQuotaProject() {
	a.invalidated++
}

type fakePublicAPIClient struct {
	mu               sync.Mutex
	listed           []ListedAssignment
	listFn           func(ctx context.Context) ([]ListedAssignment, error)
	createPublicFn   func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error)
	getPublicFn      func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error)
	deletePublicFn   func(ctx context.Context, runtimeName, quotaProject string) error
	unassignFn       func(ctx context.Context, endpoint string) error
	tunnelAssignHits int
	unassigned       []string
	deletedPublic    []string
}

func (c *fakePublicAPIClient) ColabDomain() string { return "https://colab.research.google.com" }
func (c *fakePublicAPIClient) GetConsumptionUserInfo(ctx context.Context) (*ConsumptionInfo, error) {
	return &ConsumptionInfo{PaidComputeUnitsBalance: 88.5, ConsumptionRateHourly: 1.96}, nil
}
func (c *fakePublicAPIClient) ListAssignments(ctx context.Context) ([]ListedAssignment, error) {
	if c.listFn != nil {
		return c.listFn(ctx)
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	out := make([]ListedAssignment, len(c.listed))
	copy(out, c.listed)
	return out, nil
}
func (c *fakePublicAPIClient) GetAssignment(ctx context.Context, nbh, variant, accel, shape string) (*Assignment, string, error) {
	c.mu.Lock()
	c.tunnelAssignHits++
	c.mu.Unlock()
	return nil, "", errors.New("tunnel GetAssignment must not be called in non-tunnel mode")
}
func (c *fakePublicAPIClient) PostAssignment(ctx context.Context, nbh, token, variant, accel, shape string) (*Assignment, error) {
	c.mu.Lock()
	c.tunnelAssignHits++
	c.mu.Unlock()
	return nil, errors.New("tunnel PostAssignment must not be called in non-tunnel mode")
}
func (c *fakePublicAPIClient) Unassign(ctx context.Context, endpoint string) error {
	c.mu.Lock()
	c.unassigned = append(c.unassigned, endpoint)
	c.mu.Unlock()
	if c.unassignFn != nil {
		return c.unassignFn(ctx, endpoint)
	}
	c.mu.Lock()
	next := make([]ListedAssignment, 0, len(c.listed))
	for _, item := range c.listed {
		if item.Endpoint != endpoint {
			next = append(next, item)
		}
	}
	c.listed = next
	c.mu.Unlock()
	return nil
}
func (c *fakePublicAPIClient) KeepAlive(ctx context.Context, endpoint string) error { return nil }
func (c *fakePublicAPIClient) DoAuthorized(ctx context.Context, req *http.Request) (*http.Response, error) {
	return nil, errors.New("not implemented")
}
func (c *fakePublicAPIClient) ListPublicRuntimes(ctx context.Context, quotaProject string) ([]ListedAssignment, error) {
	return c.ListAssignments(ctx)
}
func (c *fakePublicAPIClient) GetPublicRuntime(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
	if c.getPublicFn != nil {
		return c.getPublicFn(ctx, runtimeName, quotaProject)
	}
	return nil, &colabclient.ColabOneRequestError{StatusCode: http.StatusNotFound, Reason: "Not Found"}
}
func (c *fakePublicAPIClient) CreatePublicRuntime(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
	if c.createPublicFn != nil {
		return c.createPublicFn(ctx, runtimeID, requestID, variant, accel, shape, quotaProject)
	}
	return nil, errors.New("createPublicFn not configured")
}
func (c *fakePublicAPIClient) DeletePublicRuntime(ctx context.Context, runtimeName, quotaProject string) error {
	c.mu.Lock()
	c.deletedPublic = append(c.deletedPublic, runtimeName)
	c.mu.Unlock()
	if c.deletePublicFn != nil {
		return c.deletePublicFn(ctx, runtimeName, quotaProject)
	}
	return nil
}

type staticZipBundler struct{}

func (staticZipBundler) BuildZip() ([]byte, int, error) {
	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	w, _ := zw.Create("colabone/server/vm_boot.py")
	_, _ = w.Write([]byte("print('COLABONE_READY=1')"))
	_ = zw.Close()
	return buf.Bytes(), 1, nil
}

type noopContents struct{}

func (noopContents) UploadBytes(ctx context.Context, baseURL, proxyToken, remotePath string, data []byte, timeout time.Duration) error {
	return nil
}
func (noopContents) DeleteFile(ctx context.Context, baseURL, proxyToken, remotePath string) error {
	return nil
}

type simpleBootKernel struct {
	failBoot bool
}

func (k *simpleBootKernel) Start(ctx context.Context) error { return nil }
func (k *simpleBootKernel) ExecuteCode(ctx context.Context, code string, opts ExecuteOptions) ([]KernelOutput, error) {
	if k.failBoot {
		return nil, errors.New("simulated boot failure")
	}
	return []KernelOutput{{OutputType: "stream", Name: "stdout", Text: "COLABONE_READY=1\n"}}, nil
}
func (k *simpleBootKernel) Abort()                                          {}
func (k *simpleBootKernel) Stop(ctx context.Context, shutdownKernel bool) error { return nil }
func (k *simpleBootKernel) KernelID() string                                { return "k-1" }
func (k *simpleBootKernel) SessionID() string                               { return "s-1" }

type okRoundTripper struct{}

func (okRoundTripper) RoundTrip(req *http.Request) (*http.Response, error) {
	return &http.Response{
		StatusCode: http.StatusOK,
		Body:       http.NoBody,
		Header:     make(http.Header),
		Request:    req,
	}, nil
}

func TestAllocatePublicAPI_StrictModeAndEndpointBackfill(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	client := &fakePublicAPIClient{}
	client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
		if quotaProject != "colabone-drive-proj1" {
			t.Fatalf("unexpected quota project: %q", quotaProject)
		}
		if accel != "L4" {
			t.Fatalf("unexpected accel: %q", accel)
		}
		// Simulate COLAB_INTERNAL endpoint omitted on Public API response, while
		// GET /tun/m/assignments exposes the canonical m-s-* endpoint with matching URL.
		client.mu.Lock()
		client.listed = []ListedAssignment{{
			Endpoint:     "m-s-canonical99",
			Variant:      "GPU",
			Accelerator:  "L4",
			MachineShape: "STANDARD",
			RuntimeProxyInfo: &RuntimeProxyInfo{
				URL:                   "https://8080-m-s-canonical99.prod.colab.dev",
				Token:                 "rt-tok-1",
				TokenExpiresInSeconds: 3600,
			},
		}}
		client.mu.Unlock()
		return &Assignment{
			Endpoint:     runtimeID, // fallback without m-s-
			RuntimeName:  "runtimes/" + runtimeID,
			Variant:      "GPU",
			Accelerator:  "L4",
			MachineShape: "STANDARD",
			RuntimeProxyInfo: &RuntimeProxyInfo{
				URL:                   "https://8080-m-s-canonical99.prod.colab.dev/",
				Token:                 "rt-tok-1",
				TokenExpiresInSeconds: 3600,
			},
		}, nil
	}

	auth := &fakePublicQuotaAuth{fakeAuth: fakeAuth{profile: map[string]string{"email": "u@example.com"}}}
	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:        auth,
		Vault:       vault,
		HTTPClient:  &http.Client{Transport: okRoundTripper{}},
		ClientFactory: func(assignProxy string) (ColabClient, error) {
			return client, nil
		},
		Contents:      noopContents{},
		Bundler:       staticZipBundler{},
		KernelFactory: func(opts KernelOptions) KernelClient { return &simpleBootKernel{} },
		Location:      fakeLocationInferer{},
		SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
	})

	sess, err := p.Allocate(context.Background(), "L4", AllocateOptions{
		AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API,
	})
	if err != nil {
		t.Fatalf("Allocate public_api failed: %v", err)
	}
	if client.tunnelAssignHits != 0 {
		t.Fatalf("tunnel assign must never be called in public_api mode, hits=%d", client.tunnelAssignHits)
	}
	if sess.Endpoint != "m-s-canonical99" {
		t.Fatalf("expected canonical m-s-* endpoint backfilled, got %q", sess.Endpoint)
	}
	if !strings.HasPrefix(sess.RuntimeName, "runtimes/r-") {
		t.Fatalf("expected RuntimeName persisted, got %q", sess.RuntimeName)
	}
}

func TestAllocatePublicAPI_NoFallbackOnQuotaFailureAndServiceDisabledRetry(t *testing.T) {
	t.Run("no fallback when GCP ToS required", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{}
		auth := &fakePublicQuotaAuth{
			ensureFn: func(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string) {
				return "", "gcp_tos_required"
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          auth,
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
		})
		_, err := p.Allocate(context.Background(), "G4", AllocateOptions{AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API})
		if err == nil || !strings.Contains(err.Error(), "服务条款") {
			t.Fatalf("expected GCP ToS error, got %v", err)
		}
		if client.tunnelAssignHits != 0 {
			t.Fatal("must not fall back to tunnel")
		}
	})

	t.Run("invalidates quota project once on SERVICE_DISABLED", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{}
		calls := 0
		client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
			calls++
			if calls == 1 {
				return nil, &colabclient.ColabOnePublicOperationError{
					Code:       7,
					Reason:     "SERVICE_DISABLED",
					Message:    "colaboratory.googleapis.com has not been used",
					HTTPStatus: http.StatusForbidden,
				}
			}
			return &Assignment{
				Endpoint:    "m-s-retried",
				RuntimeName: "runtimes/" + runtimeID,
				Variant:     "GPU",
				Accelerator: "G4",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-retried.prod.colab.dev",
					Token:                 "tok-2",
					TokenExpiresInSeconds: 3600,
				},
			}, nil
		}
		auth := &fakePublicQuotaAuth{
			ensureFn: func(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string) {
				if forceRefresh {
					return "colabone-drive-fresh", "created_colabone_project"
				}
				return "colabone-drive-stale", "cached"
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          auth,
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})
		sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API})
		if err != nil {
			t.Fatalf("expected recovery after SERVICE_DISABLED refresh, got %v", err)
		}
		if auth.invalidated != 1 || calls != 2 || sess.Endpoint != "m-s-retried" {
			t.Fatalf("unexpected retry state: invalidated=%d calls=%d ep=%q", auth.invalidated, calls, sess.Endpoint)
		}
	})

	t.Run("invalidates quota project once on USER_PROJECT_DENIED", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{}
		calls := 0
		client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
			calls++
			if calls == 1 {
				return nil, &colabclient.ColabOnePublicOperationError{
					Code:       7,
					Reason:     "USER_PROJECT_DENIED",
					Message:    "Permission denied on resource project colabone-drive-deleted",
					HTTPStatus: http.StatusForbidden,
				}
			}
			if quotaProject != "colabone-drive-rebuilt" {
				t.Fatalf("expected refreshed quota project, got %q", quotaProject)
			}
			return &Assignment{
				Endpoint:    "m-s-rebuilt",
				RuntimeName: "runtimes/" + runtimeID,
				Variant:     "GPU",
				Accelerator: "G4",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-rebuilt.prod.colab.dev",
					Token:                 "tok-rebuilt",
					TokenExpiresInSeconds: 3600,
				},
			}, nil
		}
		auth := &fakePublicQuotaAuth{
			ensureFn: func(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string) {
				if forceRefresh {
					return "colabone-drive-rebuilt", "created_colabone_project"
				}
				return "colabone-drive-deleted", "cached"
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          auth,
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})
		sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API})
		if err != nil {
			t.Fatalf("expected recovery after USER_PROJECT_DENIED refresh, got %v", err)
		}
		if auth.invalidated != 1 || calls != 2 || sess.Endpoint != "m-s-rebuilt" {
			t.Fatalf("unexpected retry state: invalidated=%d calls=%d ep=%q", auth.invalidated, calls, sess.Endpoint)
		}
	})
}

func TestStartWebTakeover_GuidedWaitAndCancelSemantics(t *testing.T) {
	t.Run("ignores baseline and CPU, adopts newly appeared web GPU", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})

		poll := 0
		client := &fakePublicAPIClient{}
		client.listFn = func(ctx context.Context) ([]ListedAssignment, error) {
			poll++
			// Baseline has pre-existing m-s-oldgpu; poll 2 adds a new CPU; poll 3 adds new L4 GPU.
			base := []ListedAssignment{
				{
					Endpoint:     "m-s-oldgpu",
					Variant:      "GPU",
					Accelerator:  "T4",
					MachineShape: "STANDARD",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   "https://8080-m-s-oldgpu.prod.colab.dev",
						Token:                 "old-tok",
						TokenExpiresInSeconds: 3600,
					},
				},
			}
			if poll >= 3 {
				base = append(base, ListedAssignment{
					Endpoint:     "m-s-newcpu",
					Variant:      "DEFAULT",
					Accelerator:  "NONE",
					MachineShape: "STANDARD",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   "https://8080-m-s-newcpu.prod.colab.dev",
						Token:                 "cpu-tok",
						TokenExpiresInSeconds: 3600,
					},
				})
			}
			if poll >= 4 {
				base = append(base, ListedAssignment{
					Endpoint:     "m-s-newwebgpu",
					Variant:      "GPU",
					Accelerator:  "L4",
					MachineShape: "STANDARD",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   "https://8080-m-s-newwebgpu.prod.colab.dev",
						Token:                 "new-tok",
						TokenExpiresInSeconds: 3600,
					},
				})
			}
			return base, nil
		}

		var sawWaiting bool
		var sawTakeoverURL string
		var sawAllocatedGPU string
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:                    &fakeAuth{profile: map[string]string{"email": "user@example.com"}},
			Vault:                   vault,
			HTTPClient:              &http.Client{Transport: okRoundTripper{}},
			ClientFactory:           func(string) (ColabClient, error) { return client, nil },
			Contents:                noopContents{},
			Bundler:                 staticZipBundler{},
			KernelFactory:           func(opts KernelOptions) KernelClient { return &simpleBootKernel{} },
			Location:                fakeLocationInferer{},
			WebTakeoverPollInterval: 5 * time.Millisecond,
			SleepFn:                 func(ctx context.Context, d time.Duration) error { return nil },
		})

		rem, err := p.Start(context.Background(), "G4", nil, StartOptions{
			AssignMode:          COLABONE_ASSIGN_MODE_WEB_TAKEOVER,
			WebTakeoverAuthUser: "authuser=3",
			OnRetryState: func(state map[string]any) {
				if v, _ := state["web_takeover_waiting"].(bool); v {
					sawWaiting = true
					sawTakeoverURL, _ = state["web_takeover_url"].(string)
				}
				if v, _ := state["allocated"].(bool); v {
					sawAllocatedGPU, _ = state["gpu"].(string)
				}
			},
		})
		if err != nil {
			t.Fatalf("web takeover Start failed: %v", err)
		}
		if !sawWaiting {
			t.Fatal("expected web_takeover_waiting state emitted")
		}
		if sawTakeoverURL != "https://colab.research.google.com/?authuser=3#create=true" {
			t.Fatalf("expected authuser=3 takeover URL, got %q", sawTakeoverURL)
		}
		if rem["endpoint"] != "m-s-newwebgpu" {
			t.Fatalf("expected newly appeared web GPU adopted, got %#v", rem["endpoint"])
		}
		if rem["gpu"] != "L4" || sawAllocatedGPU != "L4" {
			t.Fatalf("expected actual adopted GPU L4 (not default G4), got rem=%v state=%q", rem["gpu"], sawAllocatedGPU)
		}
	})

	t.Run("cancel during wait does not release anything", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		client := &fakePublicAPIClient{
			listed: []ListedAssignment{{
				Endpoint:    "m-s-existing",
				Variant:     "GPU",
				Accelerator: "T4",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-existing.prod.colab.dev",
					Token:                 "tok",
					TokenExpiresInSeconds: 3600,
				},
			}},
		}
		cancelCh := make(chan struct{})
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:                    &fakeAuth{profile: map[string]string{"email": "user@example.com"}},
			Vault:                   vault,
			ClientFactory:           func(string) (ColabClient, error) { return client, nil },
			WebTakeoverPollInterval: 50 * time.Millisecond,
		})
		go func() {
			time.Sleep(15 * time.Millisecond)
			close(cancelCh)
		}()
		_, err := p.Start(context.Background(), "G4", nil, StartOptions{
			AssignMode: COLABONE_ASSIGN_MODE_WEB_TAKEOVER,
			CancelCh:   cancelCh,
		})
		if !errors.Is(err, ErrAllocationCancelled) {
			t.Fatalf("expected ErrAllocationCancelled, got %v", err)
		}
		if len(client.unassigned) != 0 {
			t.Fatalf("cancelling before adoption must not release any VM, released=%v", client.unassigned)
		}
	})
}

func TestStartManualAdopt_SuccessAndRollbackReleasesVM(t *testing.T) {
	t.Run("boot failure after manual adopt rolls back and releases VM", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		client := &fakePublicAPIClient{
			listed: []ListedAssignment{{
				Endpoint:     "m-s-webext1",
				Variant:      "GPU",
				Accelerator:  "A100",
				MachineShape: "HIGH_RAM",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-webext1.prod.colab.dev",
					Token:                 "tok-ext",
					TokenExpiresInSeconds: 3600,
				},
			}},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakeAuth{profile: map[string]string{"email": "user@example.com"}},
			Vault:         vault,
			HTTPClient:    &http.Client{Transport: okRoundTripper{}},
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			Contents:      noopContents{},
			Bundler:       staticZipBundler{},
			KernelFactory: func(opts KernelOptions) KernelClient { return &simpleBootKernel{failBoot: true} },
			Location:      fakeLocationInferer{},
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})

		_, err := p.Start(context.Background(), "", nil, StartOptions{
			AdoptEndpoint: "m-s-webext1",
		})
		if err == nil {
			t.Fatal("expected boot failure error")
		}
		if len(client.unassigned) != 1 || client.unassigned[0] != "m-s-webext1" {
			t.Fatalf("expected rollback to release adopted VM m-s-webext1, unassigned=%v", client.unassigned)
		}
		if len(p.ManagedEndpoints()) != 0 {
			t.Fatalf("expected local session cleaned up after rollback, got %v", p.ManagedEndpoints())
		}
	})

	t.Run("rejects non-GPU external endpoint", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		client := &fakePublicAPIClient{
			listed: []ListedAssignment{{
				Endpoint:    "m-s-cpuonly",
				Variant:     "DEFAULT",
				Accelerator: "NONE",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-cpuonly.prod.colab.dev",
					Token:                 "tok-cpu",
					TokenExpiresInSeconds: 3600,
				},
			}},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakeAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
		})
		_, err := p.Start(context.Background(), "", nil, StartOptions{AdoptEndpoint: "m-s-cpuonly"})
		if err == nil || !strings.Contains(err.Error(), "仅支持接管 GPU") {
			t.Fatalf("expected non-GPU rejection, got %v", err)
		}
		if len(client.unassigned) != 0 {
			t.Fatalf("rejected non-GPU must not be unassigned, got %v", client.unassigned)
		}
	})
}

type fakeFileExistsContents struct {
	noopContents
	existing map[string]bool
	seenPath string
}

func (f *fakeFileExistsContents) FileExists(ctx context.Context, baseURL, proxyToken, remotePath string) (bool, error) {
	f.seenPath = remotePath
	return f.existing[remotePath], nil
}

func TestPublicAPIFallbackEndpoint_AccountAndReleaseAllAndMissingRecovery(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	// Stored Public API session with fallback r-* endpoint when COLAB_INTERNAL
	// m-s-* endpoint was not yet available at allocation time.
	sess := &ColabOneSessionState{
		Name:         "colabone",
		Endpoint:     "r-fallback-1",
		RuntimeName:  "runtimes/r-fallback-1",
		Token:        "tok-pub",
		URL:          "https://8080-m-s-realpub.prod.colab.dev",
		Variant:      "GPU",
		Accelerator:  "G4",
		MachineShape: "STANDARD",
	}

	publicAlive := true
	client := &fakePublicAPIClient{
		listed: []ListedAssignment{{
			Endpoint:     "m-s-realpub",
			Variant:      "GPU",
			Accelerator:  "G4",
			MachineShape: "STANDARD",
			RuntimeProxyInfo: &RuntimeProxyInfo{
				URL:                   "https://8080-m-s-realpub.prod.colab.dev/",
				Token:                 "tok-pub",
				TokenExpiresInSeconds: 3600,
			},
		}},
	}
	client.getPublicFn = func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
		if !publicAlive || runtimeName != "runtimes/r-fallback-1" {
			return nil, &colabclient.ColabOneRequestError{StatusCode: http.StatusNotFound}
		}
		return &Assignment{
			Endpoint:    "r-fallback-1",
			RuntimeName: "runtimes/r-fallback-1",
			Variant:     "GPU",
			Accelerator: "G4",
			RuntimeProxyInfo: &RuntimeProxyInfo{
				URL:                   "https://8080-m-s-realpub.prod.colab.dev",
				Token:                 "tok-pub",
				TokenExpiresInSeconds: 3600,
			},
		}, nil
	}
	client.deletePublicFn = func(ctx context.Context, runtimeName, quotaProject string) error {
		publicAlive = false
		return nil
	}
	client.unassignFn = func(ctx context.Context, endpoint string) error {
		client.mu.Lock()
		client.listed = nil
		client.mu.Unlock()
		publicAlive = false
		return nil
	}

	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:          &fakePublicQuotaAuth{fakeAuth: fakeAuth{profile: map[string]string{"email": "u@example.com"}}},
		Vault:         vault,
		ClientFactory: func(string) (ColabClient, error) { return client, nil },
		Location:      fakeLocationInferer{},
		SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
	})
	if err := p.SaveSession(sess, true); err != nil {
		t.Fatalf("SaveSession: %v", err)
	}

	// 1) Account() MUST recognize m-s-realpub via URL match as our managed r-fallback-1 (NOT external!).
	acct, err := p.Account(context.Background())
	if err != nil {
		t.Fatalf("Account: %v", err)
	}
	insts, _ := acct["instances"].([]map[string]any)
	if len(insts) != 1 || insts[0]["id"] != "r-fallback-1" || insts[0]["managed"] != true || insts[0]["active"] != true {
		t.Fatalf("expected fallback Public API session recognized as managed active instance, got %#v", insts)
	}

	// 2) confirmColabOneMissingAssignment MUST match by URL and NOT falsely drop ownership.
	matched, missing, recErr := p.confirmColabOneMissingAssignment(context.Background(), client, sess, nil)
	if recErr != nil || missing || matched == nil {
		t.Fatalf("expected URL match during missing assignment confirmation, matched=%v missing=%v err=%v", matched, missing, recErr)
	}

	// 3) ReleaseAll targeting r-fallback-1 MUST resolve canonical m-s-realpub and stop it cleanly.
	if _, err := p.ReleaseAll(context.Background(), []string{"r-fallback-1"}, nil); err != nil {
		t.Fatalf("ReleaseAll failed: %v", err)
	}
	if len(client.unassigned) != 1 || client.unassigned[0] != "m-s-realpub" {
		t.Fatalf("expected canonical m-s-realpub unassigned via ReleaseAll, unassigned=%v", client.unassigned)
	}
	if len(p.ManagedEndpoints()) != 0 {
		t.Fatalf("expected managed session cleared after ReleaseAll, got %v", p.ManagedEndpoints())
	}
}

func TestProbeExternalRemoteColabOne(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})
	client := &fakePublicAPIClient{
		listed: []ListedAssignment{{
			Endpoint:    "m-s-ext-boot",
			Variant:     "GPU",
			Accelerator: "L4",
			RuntimeProxyInfo: &RuntimeProxyInfo{
				URL:                   "https://8080-m-s-ext-boot.prod.colab.dev",
				Token:                 "ext-tok",
				TokenExpiresInSeconds: 3600,
			},
		}},
	}
	contents := &fakeFileExistsContents{
		existing: map[string]bool{"content/colabone-boot.json": true},
	}
	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:          &fakeAuth{},
		Vault:         vault,
		ClientFactory: func(string) (ColabClient, error) { return client, nil },
		Contents:      contents,
	})
	hasBoot, err := p.ProbeExternalRemoteColabOne(context.Background(), "m-s-ext-boot")
	if err != nil || !hasBoot {
		t.Fatalf("expected ProbeExternalRemoteColabOne=true, got %v err=%v", hasBoot, err)
	}
	if contents.seenPath != "content/colabone-boot.json" {
		t.Fatalf("unexpected probed path: %q", contents.seenPath)
	}
}

func TestAllocatePublicAPI_RuntimeIDRotationPolicy(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	var seenIDs []string
	var seenReqIDs []string
	attempt := 0
	client := &fakePublicAPIClient{}
	client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
		attempt++
		seenIDs = append(seenIDs, runtimeID)
		seenReqIDs = append(seenReqIDs, requestID)
		switch attempt {
		case 1:
			// Transient HTTP 502: runtimeID & requestID MUST NOT rotate (AIP-155 idempotency).
			return nil, &colabclient.ColabOneRequestError{StatusCode: http.StatusBadGateway}
		case 2:
			// HTTP 409 ALREADY_EXISTS while previous uncertain LRO is still provisioning:
			// MUST retry with same runtimeID & requestID rather than aborting!
			return nil, &colabclient.ColabOnePublicOperationError{
				Code:       6,
				Reason:     "ALREADY_EXISTS",
				Message:    "runtime already exists and is provisioning",
				HTTPStatus: http.StatusConflict,
			}
		case 3:
			// Explicit ACCELERATOR_UNAVAILABLE: BOTH runtimeID & requestID MUST rotate for next fresh LRO.
			return nil, &colabclient.ColabOnePublicOperationError{
				Code:       9,
				Reason:     "ACCELERATOR_UNAVAILABLE",
				Message:    "No GPU backends available",
				HTTPStatus: http.StatusServiceUnavailable,
			}
		default:
			return &Assignment{
				Endpoint:    "m-s-rotated-ok",
				RuntimeName: "runtimes/" + runtimeID,
				Variant:     "GPU",
				Accelerator: "G4",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-rotated-ok.prod.colab.dev",
					Token:                 "tok-ok",
					TokenExpiresInSeconds: 3600,
				},
			}, nil
		}
	}

	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:          &fakePublicQuotaAuth{fakeAuth: fakeAuth{profile: map[string]string{"email": "u@example.com"}}},
		Vault:         vault,
		ClientFactory: func(string) (ColabClient, error) { return client, nil },
		SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
	})
	sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{
		AssignMode:  COLABONE_ASSIGN_MODE_PUBLIC_API,
		MaxAttempts: 5,
	})
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if sess.Endpoint != "m-s-rotated-ok" || len(seenIDs) != 4 {
		t.Fatalf("unexpected allocation result: ep=%q ids=%v", sess.Endpoint, seenIDs)
	}
	if seenIDs[0] != seenIDs[1] || seenIDs[1] != seenIDs[2] {
		t.Fatalf("expected runtimeID preserved across 502 and 409, got %v", seenIDs)
	}
	if seenReqIDs[0] != seenReqIDs[1] || seenReqIDs[1] != seenReqIDs[2] {
		t.Fatalf("expected requestID preserved across 502 and 409 (AIP-155), got %v", seenReqIDs)
	}
	if seenIDs[2] == seenIDs[3] || seenReqIDs[2] == seenReqIDs[3] {
		t.Fatalf("expected runtimeID & requestID rotated after explicit ACCELERATOR_UNAVAILABLE, ids=%v reqIDs=%v", seenIDs, seenReqIDs)
	}
}

type fakeDriveMounterCapture struct {
	endpoint string
}

func (f *fakeDriveMounterCapture) DryrunCheck(ctx context.Context) (bool, string, error) {
	return true, "", nil
}
func (f *fakeDriveMounterCapture) Hook(msg map[string]any, reply func(payload map[string]any) error) bool {
	return false
}
func (f *fakeDriveMounterCapture) Stop()    {}
func (f *fakeDriveMounterCapture) Err() error { return nil }

func TestDriveFS_ResolvesCanonicalTunnelEndpointForFallbackPublicAPISession(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	client := &fakePublicAPIClient{
		listed: []ListedAssignment{{
			Endpoint:    "m-s-drivefs-real",
			Variant:     "GPU",
			Accelerator: "G4",
			RuntimeProxyInfo: &RuntimeProxyInfo{
				URL:                   "https://8080-m-s-drivefs-real.prod.colab.dev/",
				Token:                 "tok-drive",
				TokenExpiresInSeconds: 3600,
			},
		}},
	}
	var capturedEP string
	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:          &fakePublicQuotaAuth{fakeAuth: fakeAuth{profile: map[string]string{"email": "u@example.com"}}},
		Vault:         vault,
		ClientFactory: func(string) (ColabClient, error) { return client, nil },
		DriveMounterFactory: func(c ColabClient, endpoint string, opts DriveMountOptions) DriveMounter {
			capturedEP = endpoint
			return &fakeDriveMounterCapture{endpoint: endpoint}
		},
	})
	exp := time.Now().UTC().Add(30 * time.Minute)
	if err := p.SaveSession(&ColabOneSessionState{
		Name:           "colabone",
		Endpoint:       "r-fallback-drive",
		RuntimeName:    "runtimes/r-fallback-drive",
		Token:          "tok-drive",
		URL:            "https://8080-m-s-drivefs-real.prod.colab.dev",
		TokenExpiresAt: &exp,
		Variant:        "GPU",
		Accelerator:    "G4",
		MachineShape:   "STANDARD",
	}, true); err != nil {
		t.Fatalf("SaveSession: %v", err)
	}

	ok, _, err := p.CheckColabDriveFSAuth(context.Background(), "r-fallback-drive")
	if err != nil || !ok {
		t.Fatalf("CheckColabDriveFSAuth failed: ok=%v err=%v", ok, err)
	}
	if capturedEP != "m-s-drivefs-real" {
		t.Fatalf("expected DriveFS mounter to receive canonical m-s-drivefs-real endpoint, got %q", capturedEP)
	}
}

func TestAllocatePublicAPI_RotatesRequestIDOnCompletedLROUnavailableAndRetries429AndQuotaPropagation(t *testing.T) {
	t.Run("rotates requestId on completed LRO UNAVAILABLE and backs off on transient 429", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{}
		var seenReqIDs []string
		var seenRTIDs []string
		var slept []time.Duration
		calls := 0
		client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
			calls++
			seenReqIDs = append(seenReqIDs, requestID)
			seenRTIDs = append(seenRTIDs, runtimeID)
			switch calls {
			case 1:
				// Completed LRO with gRPC UNAVAILABLE (code 14), Reason == "" (real Colab G4 behavior).
				return nil, &colabclient.ColabOnePublicOperationError{
					Code:          14,
					Reason:        "",
					Message:       "No G4 capacity available",
					HTTPStatus:    http.StatusServiceUnavailable,
					OperationDone: true,
				}
			case 2:
				// Direct HTTP 429 rate limit with Retry-After=20s; must back off and keep queuing.
				return nil, &colabclient.ColabOnePublicOperationError{
					Code:              429,
					Reason:            "",
					Message:           "Too many requests",
					HTTPStatus:        http.StatusTooManyRequests,
					RetryAfterSeconds: 20,
				}
			default:
				return &Assignment{
					Endpoint:    "m-s-g4-ok",
					RuntimeName: "runtimes/" + runtimeID,
					Variant:     "GPU",
					Accelerator: "G4",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   "https://8080-m-s-g4-ok.prod.colab.dev",
						Token:                 "tok-g4",
						TokenExpiresInSeconds: 3600,
					},
				}, nil
			}
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn: func(ctx context.Context, d time.Duration) error {
				slept = append(slept, d)
				return nil
			},
		})
		sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{
			AssignMode:        COLABONE_ASSIGN_MODE_PUBLIC_API,
			UnlimitedAttempts: true,
		})
		if err != nil {
			t.Fatalf("expected Public API allocation to recover after UNAVAILABLE + 429, got %v", err)
		}
		if sess.Endpoint != "m-s-g4-ok" || calls != 3 {
			t.Fatalf("unexpected session/calls: ep=%q calls=%d", sess.Endpoint, calls)
		}
		if seenReqIDs[0] == seenReqIDs[1] || seenRTIDs[0] == seenRTIDs[1] {
			t.Fatalf("must rotate requestId+runtimeId after completed LRO UNAVAILABLE: reqIDs=%v rtIDs=%v", seenReqIDs, seenRTIDs)
		}
		if seenReqIDs[1] == seenReqIDs[2] || seenRTIDs[1] == seenRTIDs[2] {
			t.Fatalf("must rotate requestId+runtimeId after front-door HTTP 429: reqIDs=%v rtIDs=%v", seenReqIDs, seenRTIDs)
		}
		if len(slept) < 2 || slept[1] < 20*time.Second {
			t.Fatalf("expected Retry-After >= 20s backoff on 429, slept=%v", slept)
		}
	})

	t.Run("waits through ServiceUsage propagation after enabling fresh quota project", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{}
		calls := 0
		client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
			calls++
			if calls <= 3 {
				return nil, &colabclient.ColabOnePublicOperationError{
					Code:       7,
					Reason:     "USER_PROJECT_DENIED",
					Message:    "Permission denied on resource project while propagating",
					HTTPStatus: http.StatusForbidden,
				}
			}
			return &Assignment{
				Endpoint:    "m-s-prop-ok",
				RuntimeName: "runtimes/" + runtimeID,
				Variant:     "GPU",
				Accelerator: "G4",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:                   "https://8080-m-s-prop-ok.prod.colab.dev",
					Token:                 "tok-prop",
					TokenExpiresInSeconds: 3600,
				},
			}, nil
		}
		auth := &fakePublicQuotaAuth{
			ensureFn: func(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string) {
				if forceRefresh {
					return "colabone-drive-fresh", "created_colabone_project"
				}
				return "colabone-drive-stale", "cached"
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          auth,
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})
		sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{
			AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API,
		})
		if err != nil {
			t.Fatalf("expected recovery during ServiceUsage propagation, got %v", err)
		}
		if auth.invalidated != 1 || calls != 4 || sess.Endpoint != "m-s-prop-ok" {
			t.Fatalf("unexpected state: invalidated=%d calls=%d ep=%q", auth.invalidated, calls, sess.Endpoint)
		}
	})

	t.Run("permanent QUOTA_EXCEEDED_USAGE_TIME still fails fast without retrying", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{}
		calls := 0
		client.createPublicFn = func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
			calls++
			return nil, &colabclient.ColabOnePublicOperationError{
				Code:          9,
				Reason:        "QUOTA_EXCEEDED_USAGE_TIME",
				Message:       "Usage quota exceeded",
				HTTPStatus:    http.StatusTooManyRequests,
				OperationDone: true,
			}
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})
		_, err := p.Allocate(context.Background(), "G4", AllocateOptions{
			AssignMode:        COLABONE_ASSIGN_MODE_PUBLIC_API,
			UnlimitedAttempts: true,
		})
		if err == nil || calls != 1 {
			t.Fatalf("expected permanent QUOTA_EXCEEDED_USAGE_TIME to fail immediately, calls=%d err=%v", calls, err)
		}
	})

	t.Run("treats gpu-g4-s-* as canonical tunnel endpoint without redundant list probes", func(t *testing.T) {
		vault := newMemoryVault()
		listCalls := 0
		unassignEP := ""
		client := &fakePublicAPIClient{
			listFn: func(ctx context.Context) ([]ListedAssignment, error) {
				listCalls++
				return nil, nil
			},
			createPublicFn: func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
				return &Assignment{
					Endpoint:    "gpu-g4-s-use5a3-abc123",
					RuntimeName: "runtimes/" + runtimeID,
					Variant:     "GPU",
					Accelerator: "G4",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   "https://8080-gpu-g4-s-use5a3-abc123-a.us-east5.prod.r.colab.dev",
						Token:                 "tok-g4-canon",
						TokenExpiresInSeconds: 3600,
					},
				}, nil
			},
			unassignFn: func(ctx context.Context, endpoint string) error {
				unassignEP = endpoint
				return nil
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
		})
		sess, err := p.Allocate(context.Background(), "G4", AllocateOptions{
			AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API,
		})
		if err != nil {
			t.Fatalf("Allocate failed: %v", err)
		}
		if sess.Endpoint != "gpu-g4-s-use5a3-abc123" || listCalls != 0 {
			t.Fatalf("expected canonical gpu-g4-s-* endpoint with 0 redundant ListAssignments calls, got ep=%q listCalls=%d", sess.Endpoint, listCalls)
		}
		if resolved := p.resolveTunnelEndpoint(context.Background(), client, sess); resolved != "gpu-g4-s-use5a3-abc123" || listCalls != 0 {
			t.Fatalf("expected resolveTunnelEndpoint to recognize gpu-g4-s-* directly, got %q listCalls=%d", resolved, listCalls)
		}
		if err := p.unassignOrDeleteRuntime(context.Background(), client, sess.Endpoint, sess.RuntimeName, ""); err != nil || unassignEP != "gpu-g4-s-use5a3-abc123" {
			t.Fatalf("expected direct Unassign on canonical gpu-g4-s-*, got err=%v unassignEP=%q", err, unassignEP)
		}
	})
}

func TestPublicRuntimeExistsNon404ErrorsDoNotConfirmStoppedOrDropSession(t *testing.T) {
	err503 := &colabclient.ColabOneRequestError{StatusCode: http.StatusServiceUnavailable, Reason: "Service Unavailable"}
	err404 := &colabclient.ColabOneRequestError{StatusCode: http.StatusNotFound, Reason: "Not Found"}

	newSession := func() *ColabOneSessionState {
		exp := time.Now().Add(time.Hour)
		return &ColabOneSessionState{
			Name:               "colabone",
			Endpoint:           "r-pub-err-1",
			RuntimeName:        "runtimes/r-pub-err-1",
			Token:              "tok-pub",
			URL:                "https://8080-m-s-puberr.prod.colab.dev",
			TokenExpiresAt:     &exp,
			Variant:            "GPU",
			Accelerator:        "L4",
			MachineShape:       "STANDARD",
			ServiceSupervision: true,
		}
	}

	t.Run("Release_Non404_503_DoesNotConfirmStopped", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		getCalls := 0
		client := &fakePublicAPIClient{
			getPublicFn: func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
				getCalls++
				return nil, err503
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})
		_ = p.SaveSession(newSession(), true)

		if _, err := p.Release(context.Background(), "r-pub-err-1", nil); err == nil {
			t.Fatal("Release must not confirm stopped when GetPublicRuntime returns HTTP 503")
		}
		if getCalls < 15 {
			t.Fatalf("expected Release to retry transient 503 across confirmation loop, got %d get calls", getCalls)
		}
		if len(p.ManagedEndpoints()) != 1 {
			t.Fatalf("Release must not clear local session on unconfirmed 503, managed=%v", p.ManagedEndpoints())
		}
	})

	t.Run("ReleaseAll_Non404_QuotaError_DoesNotConfirmStopped", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		client := &fakePublicAPIClient{}
		auth := &fakePublicQuotaAuth{
			ensureFn: func(ctx context.Context, onLog LogFn, forceRefresh bool) (string, string) {
				return "", "network_error"
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          auth,
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
		})
		_ = p.SaveSession(newSession(), true)

		if _, err := p.ReleaseAll(context.Background(), []string{"r-pub-err-1"}, nil); err == nil {
			t.Fatal("ReleaseAll must fail instead of declaring stopped when quota project lookup fails")
		}
		if len(p.ManagedEndpoints()) != 1 {
			t.Fatalf("ReleaseAll must preserve local session on quota project error, managed=%v", p.ManagedEndpoints())
		}
	})

	t.Run("SessionRefresh_Non404_503_PreservesSession", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		client := &fakePublicAPIClient{
			getPublicFn: func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
				return nil, err503
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
		})
		_ = p.SaveSession(newSession(), true)

		if _, err := p.Session(context.Background(), true, "r-pub-err-1", false); err == nil {
			t.Fatal("Session(refresh=true) must return error on HTTP 503 instead of clearing session")
		}
		if len(p.ManagedEndpoints()) != 1 {
			t.Fatalf("Session(refresh=true) must not drop ownership on 503, managed=%v", p.ManagedEndpoints())
		}
	})

	t.Run("ConfirmMissingAssignment_Non404_503_PropagatesError", func(t *testing.T) {
		vault := newMemoryVault()
		client := &fakePublicAPIClient{
			getPublicFn: func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
				return nil, err503
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
		})
		sess := newSession()
		_ = p.SaveSession(sess, true)

		matched, missing, err := p.confirmColabOneMissingAssignment(context.Background(), client, sess, nil)
		if err == nil || missing || matched != nil {
			t.Fatalf("expected confirmation error without false absence, got matched=%v missing=%v err=%v", matched, missing, err)
		}
	})

	t.Run("Account_Non404_PreservesSession_404_DropsIt", func(t *testing.T) {
		vault := newMemoryVault()
		_ = vault.Set("colab", map[string]any{"token": "tok"})
		var getErr error = err503
		client := &fakePublicAPIClient{
			getPublicFn: func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
				return nil, getErr
			},
		}
		p := NewColabOneProvider(ColabOneProviderConfig{
			Auth:          &fakePublicQuotaAuth{fakeAuth: fakeAuth{profile: map[string]string{"email": "u@example.com"}}},
			Vault:         vault,
			ClientFactory: func(string) (ColabClient, error) { return client, nil },
			Location:      fakeLocationInferer{},
		})
		_ = p.SaveSession(newSession(), true)

		acct503, err := p.Account(context.Background())
		if err != nil {
			t.Fatalf("Account on 503 failed unexpectedly: %v", err)
		}
		if insts, _ := acct503["instances"].([]map[string]any); len(insts) != 1 || insts[0]["id"] != "r-pub-err-1" {
			t.Fatalf("expected managed session kept visible on 503, got %#v", insts)
		}

		getErr = err404
		acct404, err := p.Account(context.Background())
		if err != nil {
			t.Fatalf("Account on 404 failed unexpectedly: %v", err)
		}
		if insts, _ := acct404["instances"].([]map[string]any); len(insts) != 0 {
			t.Fatalf("expected confirmed 404 session omitted from Account(), got %#v", insts)
		}
	})
}

func TestReleaseCanonicalPublicAPIRuntimeChecksPublicRuntimeExists(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	publicAlive := true
	deleteCalls := 0
	getCalls := 0
	client := &fakePublicAPIClient{
		unassignFn: func(ctx context.Context, endpoint string) error {
			return &colabclient.ColabOneRequestError{StatusCode: http.StatusServiceUnavailable, Reason: "Unavailable"}
		},
		deletePublicFn: func(ctx context.Context, runtimeName, quotaProject string) error {
			deleteCalls++
			if deleteCalls == 1 {
				return &colabclient.ColabOneRequestError{StatusCode: http.StatusServiceUnavailable, Reason: "Unavailable"}
			}
			publicAlive = false
			return nil
		},
		getPublicFn: func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
			getCalls++
			if publicAlive {
				return &Assignment{
					Endpoint:    "gpu-g4-s-use5a3-canon1",
					RuntimeName: runtimeName,
					Variant:     "GPU",
					Accelerator: "G4",
				}, nil
			}
			return nil, &colabclient.ColabOneRequestError{StatusCode: http.StatusNotFound, Reason: "Not Found"}
		},
	}

	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:          &fakePublicQuotaAuth{},
		Vault:         vault,
		ClientFactory: func(string) (ColabClient, error) { return client, nil },
		SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
	})
	_ = p.SaveSession(&ColabOneSessionState{
		Name:        "colabone",
		Endpoint:    "gpu-g4-s-use5a3-canon1",
		RuntimeName: "runtimes/r-canon-1",
		Token:       "tok-g4",
		URL:         "https://8080-gpu-g4-s-use5a3-canon1.prod.colab.dev",
		Variant:     "GPU",
		Accelerator: "G4",
	}, true)

	if _, err := p.Release(context.Background(), "gpu-g4-s-use5a3-canon1", nil); err != nil {
		t.Fatalf("Release failed: %v", err)
	}
	if deleteCalls != 2 {
		t.Fatalf("expected initial DeletePublicRuntime + retry at attempt 2, got %d delete calls", deleteCalls)
	}
	if getCalls < 4 {
		t.Fatalf("expected canonical Public API runtime to be polled via GetPublicRuntime, got %d calls", getCalls)
	}
	if len(p.ManagedEndpoints()) != 0 {
		t.Fatalf("expected managed session cleared after confirmed 404, got %v", p.ManagedEndpoints())
	}
}

func TestAllocatePublicAPI_IncompleteAssignmentTriggersCleanup(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	var createdRuntimeName string
	client := &fakePublicAPIClient{
		createPublicFn: func(ctx context.Context, runtimeID, requestID, variant, accel, shape, quotaProject string) (*Assignment, error) {
			createdRuntimeName = "runtimes/" + runtimeID
			return &Assignment{
				Endpoint:    runtimeID,
				RuntimeName: createdRuntimeName,
				Variant:     "GPU",
				Accelerator: "L4",
				RuntimeProxyInfo: &RuntimeProxyInfo{
					URL:   "https://8080-m-s-notoken.prod.colab.dev",
					Token: "", // missing proxy token
				},
			}, nil
		},
		getPublicFn: func(ctx context.Context, runtimeName, quotaProject string) (*Assignment, error) {
			if runtimeName == createdRuntimeName {
				return &Assignment{Endpoint: strings.TrimPrefix(runtimeName, "runtimes/"), RuntimeName: runtimeName}, nil
			}
			return nil, &colabclient.ColabOneRequestError{StatusCode: http.StatusNotFound}
		},
	}

	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:          &fakePublicQuotaAuth{},
		Vault:         vault,
		ClientFactory: func(string) (ColabClient, error) { return client, nil },
		SleepFn:       func(ctx context.Context, d time.Duration) error { return nil },
	})

	if _, err := p.Allocate(context.Background(), "L4", AllocateOptions{
		AssignMode: COLABONE_ASSIGN_MODE_PUBLIC_API,
	}); err == nil {
		t.Fatal("expected Allocate to fail when CreatePublicRuntime returns missing proxy Token")
	}
	client.mu.Lock()
	deleted := append([]string(nil), client.deletedPublic...)
	client.mu.Unlock()
	if len(deleted) != 1 || deleted[0] != createdRuntimeName {
		t.Fatalf("expected incomplete Public API runtime %q to be deleted via reconciliation, deleted=%v", createdRuntimeName, deleted)
	}
}

func TestWebTakeoverAndAdoptExternalDeduplicateByProxyURL(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "tok"})

	sharedURL := "https://8080-m-s-shared99.prod.colab.dev"
	freshURL := "https://8080-m-s-fresh100.prod.colab.dev"

	poll := 0
	client := &fakePublicAPIClient{
		listFn: func(ctx context.Context) ([]ListedAssignment, error) {
			poll++
			switch poll {
			case 1:
				// adoptExternalEndpoint check: canonical alias with same proxy URL as managed r-pub-1.
				return []ListedAssignment{{
					Endpoint:    "m-s-shared99",
					Variant:     "GPU",
					Accelerator: "G4",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   sharedURL + "/",
						Token:                 "tok-shared",
						TokenExpiresInSeconds: 3600,
					},
				}}, nil
			case 2:
				// web takeover baseline snapshot (empty before canonical alias appears)
				return nil, nil
			case 3:
				// web takeover poll 1: only canonical alias of already-managed r-pub-1 appears
				return []ListedAssignment{{
					Endpoint:    "m-s-shared99",
					Variant:     "GPU",
					Accelerator: "G4",
					RuntimeProxyInfo: &RuntimeProxyInfo{
						URL:                   sharedURL + "/",
						Token:                 "tok-shared",
						TokenExpiresInSeconds: 3600,
					},
				}}, nil
			default:
				// web takeover poll 2: truly new GPU appears alongside the alias
				return []ListedAssignment{
					{
						Endpoint:    "m-s-shared99",
						Variant:     "GPU",
						Accelerator: "G4",
						RuntimeProxyInfo: &RuntimeProxyInfo{
							URL:                   sharedURL + "/",
							Token:                 "tok-shared",
							TokenExpiresInSeconds: 3600,
						},
					},
					{
						Endpoint:    "m-s-fresh100",
						Variant:     "GPU",
						Accelerator: "L4",
						RuntimeProxyInfo: &RuntimeProxyInfo{
							URL:                   freshURL,
							Token:                 "tok-fresh",
							TokenExpiresInSeconds: 3600,
						},
					},
				}, nil
			}
		},
	}

	p := NewColabOneProvider(ColabOneProviderConfig{
		Auth:                    &fakeAuth{},
		Vault:                   vault,
		ClientFactory:           func(string) (ColabClient, error) { return client, nil },
		WebTakeoverPollInterval: time.Millisecond,
		SleepFn:                 func(ctx context.Context, d time.Duration) error { return nil },
	})
	_ = p.SaveSession(&ColabOneSessionState{
		Name:        "colabone",
		Endpoint:    "r-pub-1",
		RuntimeName: "runtimes/r-pub-1",
		URL:         sharedURL,
		Token:       "tok-shared",
		Variant:     "GPU",
		Accelerator: "G4",
	}, true)

	// 1) adoptExternalEndpoint must reject m-s-shared99 because its proxy URL matches managed r-pub-1.
	if _, err := p.adoptExternalEndpoint(context.Background(), "m-s-shared99", true, nil); err == nil || !strings.Contains(err.Error(), "已由本机 ColabOne 接管") {
		t.Fatalf("expected URL-alias adoption to be rejected, got %v", err)
	}

	// 2) allocateViaWebTakeover must skip m-s-shared99 and adopt only m-s-fresh100.
	sess, err := p.allocateViaWebTakeover(context.Background(), AllocateOptions{
		AssignMode: COLABONE_ASSIGN_MODE_WEB_TAKEOVER,
		KeepActive: true,
	})
	if err != nil {
		t.Fatalf("allocateViaWebTakeover failed: %v", err)
	}
	if sess.Endpoint != "m-s-fresh100" {
		t.Fatalf("expected web takeover to skip URL alias and adopt m-s-fresh100, got %q", sess.Endpoint)
	}
}
