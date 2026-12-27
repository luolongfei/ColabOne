package provider

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"regexp"
	"strings"
	"testing"
	"time"
)

func TestShortDramaH3PrivateRPC(t *testing.T) {
	const key = "test-only-vault-placeholder"
	const episode = `{"quality":"final","delivery":"h3_1080","h3_confirmed":true}`
	var events []ColabOneOutboundRPCEvent
	var executions int
	contents := &fakeContents{}
	payload := map[string]any{
		"workflow_id": "short-drama-h3", "minimax_api_key": key, "minimax_region": "global",
		"overrides": map[string]any{"pipeline.episode_json": episode},
	}
	verifyOrdinaryBody := func(body string) {
		t.Helper()
		if strings.Contains(body, key) || strings.Contains(body, "minimax_api_key") || strings.Contains(body, "minimax_region") || !strings.Contains(body, "h3_confirmed") {
			t.Fatal("ordinary RPC body should contain confirmation only")
		}
	}
	p := NewColabOneProvider(ColabOneProviderConfig{
		Vault: newMemoryVault(), Contents: contents,
		OutboundRPCLog: func(e ColabOneOutboundRPCEvent) { events = append(events, e) },
		KernelFactory: func(opts KernelOptions) KernelClient {
			kernel := newFakeKernel(opts)
			kernel.executeFn = func(_ context.Context, code string, opts ExecuteOptions) ([]KernelOutput, error) {
				executions++
				if strings.Contains(code, key) || !strings.Contains(code, "kernel.getpass(_co_prompt)") || !opts.AllowStdin || opts.StdinHook == nil {
					t.Fatal("private RPC missing password channel")
				}
				matches := regexp.MustCompile(`_co_prompt = "(COLABONE_H3_[A-Za-z0-9]+)"`).FindStringSubmatch(code)
				if len(matches) != 2 || opts.StdinHook("unexpected prompt") != "" {
					t.Fatal("untrusted prompt accepted")
				}
				var fields map[string]string
				if err := json.Unmarshal([]byte(opts.StdinHook(matches[1])), &fields); err != nil || fields["minimax_api_key"] != key || fields["minimax_region"] != "global" || len(fields) != 2 {
					t.Fatal("missing credentials on dedicated channel")
				}
				if opts.StdinHook(matches[1]) != "" {
					t.Fatal("replayed stdin authorization")
				}
				if executions == 1 {
					inline := regexp.MustCompile(`_co_inline = "([^"]+)"`).FindStringSubmatch(code)
					if len(inline) != 2 {
						t.Fatal("short request unnecessarily written to disk")
					}
					body, err := base64.StdEncoding.DecodeString(inline[1])
					if err != nil {
						t.Fatal(err)
					}
					verifyOrdinaryBody(string(body))
					return []KernelOutput{{Text: `COLABONE_RPC={"ok":true,"value":{"id":"task-h3","error":"` + key + `"}}`}}, nil
				}
				return []KernelOutput{{Text: `COLABONE_RPC={"ok":false,"error":"` + key + `"}`}}, nil
			}
			return kernel
		},
	})
	defer p.Close()
	expires := time.Now().Add(time.Hour)
	if err := p.SaveSession(&ColabOneSessionState{Endpoint: "ep-drama", URL: "https://drama.invalid", Token: "test-token", TokenExpiresAt: &expires}, true); err != nil {
		t.Fatal(err)
	}
	if _, err := p.RPC(context.Background(), "POST", "comfyui/run", payload, "", 0); err == nil {
		t.Fatal("credentialed RPC accepted with no pinned endpoint")
	}
	result, err := p.RPC(context.Background(), "POST", "comfyui/run", payload, "ep-drama", 0)
	data, _ := json.Marshal(result)
	if err != nil || strings.Contains(string(data), key) || !strings.Contains(string(data), "task-h3") || payload["minimax_api_key"] != key {
		t.Fatal("bad inline response or mutation of caller input")
	}
	if _, err := p.RPC(context.Background(), "POST", "comfyui/run", largeRPCBody(payload), "ep-drama", 0); err == nil || strings.Contains(err.Error(), key) {
		t.Fatal("remote error leaked")
	}
	if executions != 2 || len(contents.uploads) != 1 || len(events) != 2 {
		t.Fatalf("unexpected RPC count: executed %d uploaded %d logged %d", executions, len(contents.uploads), len(events))
	}
	verifyOrdinaryBody(string(contents.uploads[0].data))
	for _, e := range events {
		if strings.Contains(e.Detail+e.Error, key) {
			t.Fatal("secret leaked to outbound diagnostics")
		}
	}
}
