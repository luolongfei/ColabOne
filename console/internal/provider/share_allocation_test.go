package provider

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"strings"
	"testing"
	"time"
)

func TestShareAllocationArmsFirstBootAndRollsBackBeforeDeployment(t *testing.T) {
	quotaErr := errors.New("share quota persistence failed")
	for _, tc := range []struct {
		name     string
		deadline float64
		err      error
		wantErr  bool
	}{
		{name: "finite_quota", deadline: float64(time.Now().Add(time.Hour).Unix())},
		{name: "explicit_unlimited", deadline: 0},
		{name: "persistence_failure", err: quotaErr, wantErr: true},
		{name: "invalid_deadline", deadline: math.NaN(), wantErr: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			srv := makeReadyServer(t, nil)
			vault := newMemoryVault()
			_ = vault.Set("colab", map[string]any{"token": "ok"})
			contents := &fakeContents{}
			allocated := false
			client := &fakeColabClient{
				listFn: func(context.Context) ([]ListedAssignment, error) {
					if allocated {
						return []ListedAssignment{{Endpoint: "ep-share", RuntimeProxyInfo: &RuntimeProxyInfo{URL: srv.URL, Token: "test-token", TokenExpiresInSeconds: 3600}}}, nil
					}
					return nil, nil
				},
				consumption: func(context.Context) (*ConsumptionInfo, error) {
					return &ConsumptionInfo{PaidComputeUnitsBalance: 100, ConsumptionRateHourly: 12}, nil
				},
				postAssign: func(context.Context, string, string, string, string, string) (*Assignment, error) {
					allocated = true
					return &Assignment{Endpoint: "ep-share", RuntimeProxyInfo: &RuntimeProxyInfo{URL: srv.URL, Token: "test-token", TokenExpiresInSeconds: 3600}}, nil
				},
				unassignFn: func(context.Context, string) error {
					allocated = false
					return nil
				},
			}
			p := NewColabOneProvider(ColabOneProviderConfig{
				Vault: vault, Auth: &fakeAuth{profile: map[string]string{"email": "test@example.com"}},
				ClientFactory: func(string) (ColabClient, error) { return client, nil },
				Contents:      contents, Bundler: &fakeBundler{bootScript: "# boot"},
				KernelFactory: func(opts KernelOptions) KernelClient {
					kernel := newFakeKernel(opts)
					kernel.executeFn = func(context.Context, string, ExecuteOptions) ([]KernelOutput, error) {
						return []KernelOutput{{OutputType: "stream", Name: "stdout", Text: "COLABONE_READY=1\n"}}, nil
					}
					return kernel
				},
			})
			calls := 0
			remote, err := p.Start(context.Background(), "T4", nil, StartOptions{
				CreateNew: true,
				OnShareAllocation: func(endpoint string, rate float64) (float64, error) {
					calls++
					if endpoint != "ep-share" || rate != 12 {
						t.Fatalf("wrong allocation metadata: endpoint=%q rate=%v", endpoint, rate)
					}
					if len(contents.uploads) != 0 || p.RemoteInfo(endpoint) != nil {
						t.Fatal("quota persistence must precede remote metadata and deployment")
					}
					return tc.deadline, tc.err
				},
			})
			if calls != 1 {
				t.Fatalf("allocation callback ran %d times", calls)
			}
			if tc.wantErr {
				if err == nil || remote != nil {
					t.Fatalf("expected safe startup failure, remote=%v err=%v", remote, err)
				}
				if tc.err != nil && !errors.Is(err, tc.err) {
					t.Fatalf("lost quota persistence error: %v", err)
				}
				if len(contents.uploads) != 0 || len(client.unassigned) != 1 || client.unassigned[0] != "ep-share" {
					t.Fatalf("failed quota must release the allocated endpoint before deployment: uploads=%d released=%v", len(contents.uploads), client.unassigned)
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if floatVal(remote["deadline"]) != tc.deadline || floatVal(p.RemoteInfo("ep-share")["deadline"]) != tc.deadline {
				t.Fatalf("remote metadata lost deadline: remote=%v stored=%v", remote, p.RemoteInfo("ep-share"))
			}
			found := false
			for _, upload := range contents.uploads {
				if upload.remotePath != "content/colabone-boot.json" {
					continue
				}
				found = true
				var config map[string]any
				if err := json.Unmarshal(upload.data, &config); err != nil {
					t.Fatal(err)
				}
				if floatVal(config["deadline"]) != tc.deadline {
					t.Fatalf("first boot must enforce persisted quota deadline: %v", config)
				}
			}
			if !found {
				t.Fatal("missing initial boot configuration")
			}
		})
	}
}

func TestShareAllocationRejectsHostRuntimeReuse(t *testing.T) {
	p := NewColabOneProvider(ColabOneProviderConfig{Vault: newMemoryVault()})
	_, err := p.Start(context.Background(), "T4", nil, StartOptions{
		OnShareAllocation: func(string, float64) (float64, error) {
			t.Fatal("share startup must not acquire an existing host allocation")
			return 0, nil
		},
	})
	if err == nil || !strings.Contains(err.Error(), "独立实例") {
		t.Fatalf("expected independent allocation requirement, got %v", err)
	}
}
