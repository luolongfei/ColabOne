package colabclient

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestCreatePublicRuntime_LROSuccessAndHeaders(t *testing.T) {
	var seenCreateBody map[string]any
	var seenQuotaHeader string
	var seenAuthUser bool
	pollCount := 0

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("authuser") != "" {
			seenAuthUser = true
		}
		seenQuotaHeader = r.Header.Get(HeaderGoogUserProject)
		if r.Header.Get("Authorization") != "Bearer tok-pub-1" {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		switch {
		case r.Method == http.MethodPost && r.URL.Path == "/v1beta/runtimes":
			if r.URL.Query().Get("runtimeId") != "r-test-1" || r.URL.Query().Get("requestId") != "req-1" {
				t.Errorf("unexpected query: %s", r.URL.RawQuery)
			}
			_ = json.NewDecoder(r.Body).Decode(&seenCreateBody)
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-create-1",
				"done": false,
			})
		case r.Method == http.MethodGet && r.URL.Path == "/v1/operations/op-create-1:wait":
			pollCount++
			if pollCount == 1 {
				_ = json.NewEncoder(w).Encode(map[string]any{
					"name": "operations/op-create-1",
					"done": false,
				})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-create-1",
				"done": true,
				"response": map[string]any{
					"name": "runtimes/r-test-1",
					"connectionInfo": map[string]any{
						"url":        "https://8080-m-s-abc123.prod.colab.dev",
						"token":      "proxy-tok-xyz",
						"expireTime": time.Now().UTC().Add(50 * time.Minute).Format(time.RFC3339),
					},
					"runtimeSpec": map[string]any{
						"variant":     "VARIANT_GPU",
						"accelerator": "L4",
						"shape":       "SHAPE_STANDARD",
					},
				},
			})
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	client := NewColabOneColabClient(
		func(context.Context) (string, error) { return "tok-pub-1", nil },
		WithColabPublicAPIDomain(srv.URL),
		WithHTTPClient(srv.Client()),
		WithPublicAPIWaitTimeout(2*time.Second),
	)

	rt, err := client.CreatePublicRuntime(
		context.Background(),
		"r-test-1",
		"req-1",
		VariantGPU,
		AcceleratorL4,
		ResolvePublicAPIShape(AcceleratorL4, true),
		"colabone-drive-1234567890",
	)
	if err != nil {
		t.Fatalf("CreatePublicRuntime failed: %v", err)
	}
	if seenAuthUser {
		t.Fatal("must not append authuser=0 to colaboratory.googleapis.com requests")
	}
	if seenQuotaHeader != "colabone-drive-1234567890" {
		t.Fatalf("expected X-Goog-User-Project header, got %q", seenQuotaHeader)
	}
	spec, _ := seenCreateBody["runtimeSpec"].(map[string]any)
	if spec["variant"] != "VARIANT_GPU" || spec["accelerator"] != "L4" {
		t.Fatalf("unexpected runtimeSpec: %#v", spec)
	}
	if spec["shape"] != PublicAPIShapeStandard {
		t.Fatalf("expected SHAPE_STANDARD for single-shape L4, got %#v", spec)
	}
	if ResolvePublicAPIShape(AcceleratorG4, true) != PublicAPIShapeStandard ||
		ResolvePublicAPIShape(AcceleratorH100, true) != PublicAPIShapeStandard ||
		ResolvePublicAPIShape(AcceleratorT4, true) != PublicAPIShapeHighMem ||
		ResolvePublicAPIShape(AcceleratorA100, false) != PublicAPIShapeStandard ||
		ResolvePublicAPIShape(AcceleratorNone, true) != PublicAPIShapeHighMem {
		t.Fatal("unexpected ResolvePublicAPIShape mapping")
	}
	a := rt.ToAssignment()
	if a.RuntimeName != "runtimes/r-test-1" || a.Endpoint != "r-test-1" || a.Accelerator != "L4" || a.Variant != VariantGPU {
		t.Fatalf("unexpected converted assignment: %+v", a)
	}
	if a.RuntimeProxyInfo.Token != "proxy-tok-xyz" || a.RuntimeProxyInfo.TokenExpiresInSeconds < 2500 {
		t.Fatalf("unexpected proxy info: %+v", a.RuntimeProxyInfo)
	}
}

func TestCreatePublicRuntime_ErrorMappingAndAlreadyExistsRecovery(t *testing.T) {
	t.Run("TOO_MANY_ACTIVE_RUNTIMES wraps ErrTooManyAssignments", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-1",
				"done": true,
				"error": map[string]any{
					"code":    9,
					"message": "too many active runtimes",
					"details": []map[string]any{
						{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "TOO_MANY_ACTIVE_RUNTIMES"},
					},
				},
			})
		}))
		defer srv.Close()
		client := NewColabOneColabClient(
			func(context.Context) (string, error) { return "tok", nil },
			WithColabPublicAPIDomain(srv.URL),
			WithHTTPClient(srv.Client()),
		)
		_, err := client.CreatePublicRuntime(context.Background(), "r-1", "req-1", VariantGPU, AcceleratorT4, PublicAPIShapeHighMem, "proj-1")
		if !errors.Is(err, ErrTooManyAssignments) {
			t.Fatalf("expected ErrTooManyAssignments, got %v", err)
		}
		if PublicAPIErrorReason(err) != "TOO_MANY_ACTIVE_RUNTIMES" {
			t.Fatalf("unexpected reason: %q", PublicAPIErrorReason(err))
		}
	})

	t.Run("FAILED_PRECONDITION capacity maps to HTTP 503", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-2",
				"done": true,
				"error": map[string]any{
					"code":    9,
					"message": "No GPU backends available",
				},
			})
		}))
		defer srv.Close()
		client := NewColabOneColabClient(
			func(context.Context) (string, error) { return "tok", nil },
			WithColabPublicAPIDomain(srv.URL),
			WithHTTPClient(srv.Client()),
		)
		_, err := client.CreatePublicRuntime(context.Background(), "r-2", "req-2", VariantGPU, AcceleratorG4, "", "proj-1")
		var opErr *ColabOnePublicOperationError
		if !errors.As(err, &opErr) || opErr.HTTPStatusCode() != http.StatusServiceUnavailable {
			t.Fatalf("expected HTTP 503 ColabOnePublicOperationError, got %v", err)
		}
	})

	t.Run("ALREADY_EXISTS recovers existing runtime", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodPost {
				w.WriteHeader(http.StatusConflict)
				_ = json.NewEncoder(w).Encode(map[string]any{
					"error": map[string]any{"code": 409, "message": "already exists", "status": "ALREADY_EXISTS"},
				})
				return
			}
			if r.Method == http.MethodGet && r.URL.Path == "/v1beta/runtimes/r-dup" {
				_ = json.NewEncoder(w).Encode(map[string]any{
					"name": "runtimes/r-dup",
					"connectionInfo": map[string]any{
						"endpoint": "m-s-existing",
						"url":      "https://8080-m-s-existing.prod.colab.dev",
						"token":    "tok-existing",
					},
					"runtimeSpec": map[string]any{
						"variant":     "VARIANT_GPU",
						"accelerator": "T4",
						"shape":       "SHAPE_HIGHMEM",
					},
				})
				return
			}
			w.WriteHeader(http.StatusNotFound)
		}))
		defer srv.Close()
		client := NewColabOneColabClient(
			func(context.Context) (string, error) { return "tok", nil },
			WithColabPublicAPIDomain(srv.URL),
			WithHTTPClient(srv.Client()),
		)
		rt, err := client.CreatePublicRuntime(context.Background(), "r-dup", "req-dup", VariantGPU, AcceleratorT4, PublicAPIShapeHighMem, "proj-1")
		if err != nil {
			t.Fatalf("expected recovery on ALREADY_EXISTS, got %v", err)
		}
		if rt.ConnectionInfo.Endpoint != "m-s-existing" {
			t.Fatalf("unexpected recovered runtime: %+v", rt)
		}
	})

	t.Run("DeletePublicRuntime and ListPublicRuntimes", func(t *testing.T) {
		deleted := false
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			switch {
			case r.Method == http.MethodGet && r.URL.Path == "/v1beta/runtimes":
				_ = json.NewEncoder(w).Encode(map[string]any{
					"runtimes": []map[string]any{
						{
							"name": "runtimes/r-list-1",
							"connectionInfo": map[string]any{
								"url":   "https://8080-m-s-list1.prod.colab.dev",
								"token": "tok-1",
							},
							"runtimeSpec": map[string]any{
								"variant":     "VARIANT_GPU",
								"accelerator": "G4",
							},
						},
					},
				})
			case r.Method == http.MethodDelete && r.URL.Path == "/v1beta/runtimes/r-list-1":
				if r.URL.Query().Get("allowMissing") != "true" {
					t.Errorf("expected allowMissing=true, got %q", r.URL.RawQuery)
				}
				deleted = true
				w.WriteHeader(http.StatusOK)
				_, _ = w.Write([]byte("{}"))
			default:
				w.WriteHeader(http.StatusNotFound)
			}
		}))
		defer srv.Close()
		client := NewColabOneColabClient(
			func(context.Context) (string, error) { return "tok", nil },
			WithColabPublicAPIDomain(srv.URL),
			WithHTTPClient(srv.Client()),
		)
		list, err := client.ListPublicRuntimes(context.Background(), "proj-1")
		if err != nil || len(list) != 1 || list[0].Name != "runtimes/r-list-1" {
			t.Fatalf("ListPublicRuntimes unexpected: %v %+v", err, list)
		}
		if err := client.DeletePublicRuntime(context.Background(), "runtimes/r-list-1", "proj-1"); err != nil || !deleted {
			t.Fatalf("DeletePublicRuntime failed: err=%v deleted=%v", err, deleted)
		}
	})
}

func TestSessionStateRuntimeNameRoundTripAndRedaction(t *testing.T) {
	raw := `{"name":"g4-1","token":"secret-proxy-tok","url":"https://proxy.colab.dev/?colab-runtime-proxy-token=secret-url","endpoint":"m-s-1","runtime_name":"runtimes/r-1","variant":"GPU","accelerator":"G4","machine_shape":"STANDARD"}`
	var st ColabOneSessionState
	if err := json.Unmarshal([]byte(raw), &st); err != nil {
		t.Fatalf("unmarshal: %v", err)
	}
	if st.RuntimeName != "runtimes/r-1" {
		t.Fatalf("expected runtime_name preserved, got %q", st.RuntimeName)
	}
	formatted := st.String()
	if strings.Contains(formatted, "secret-proxy-tok") || strings.Contains(formatted, "secret-url") {
		t.Fatalf("String() leaked secret: %s", formatted)
	}
	if !strings.Contains(formatted, "runtimes/r-1") {
		t.Fatalf("String() missing runtime_name: %s", formatted)
	}
}

func TestContentsClientFileExists(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			t.Errorf("expected GET, got %s", r.Method)
		}
		if r.URL.Query().Get("content") != "0" {
			t.Errorf("expected content=0 query param, got %q", r.URL.RawQuery)
		}
		switch r.URL.Path {
		case "/api/contents/content/colabone-boot.json":
			w.WriteHeader(http.StatusOK)
			_, _ = w.Write([]byte(`{"name":"colabone-boot.json","type":"file"}`))
		default:
			w.WriteHeader(http.StatusNotFound)
			_, _ = w.Write([]byte(`{"message":"No such file"}`))
		}
	}))
	defer srv.Close()

	cc := NewColabOneContentsClient(srv.Client())
	exists, err := cc.FileExists(context.Background(), srv.URL, "proxy-tok", "content/colabone-boot.json")
	if err != nil || !exists {
		t.Fatalf("expected existing file true, got exists=%v err=%v", exists, err)
	}
	missing, err := cc.FileExists(context.Background(), srv.URL, "proxy-tok", "content/missing.json")
	if err != nil || missing {
		t.Fatalf("expected missing file false without error, got missing=%v err=%v", missing, err)
	}
}

func TestCreatePublicRuntime_RetriesTransientWaitErrorOnSameOperation(t *testing.T) {
	postCount := 0
	waitCount := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodPost && r.URL.Path == "/v1beta/runtimes":
			postCount++
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-transient-1",
				"done": false,
			})
		case r.Method == http.MethodGet && r.URL.Path == "/v1/operations/op-transient-1:wait":
			waitCount++
			if waitCount == 1 {
				w.WriteHeader(http.StatusBadGateway)
				_, _ = w.Write([]byte("bad gateway"))
				return
			}
			if waitCount == 2 {
				w.WriteHeader(http.StatusServiceUnavailable)
				_ = json.NewEncoder(w).Encode(map[string]any{
					"error": map[string]any{"code": 503, "message": "temporary unavailable", "status": "UNAVAILABLE"},
				})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-transient-1",
				"done": true,
				"response": map[string]any{
					"name": "runtimes/r-trans-1",
					"connectionInfo": map[string]any{
						"url":   "https://8080-m-s-trans1.prod.colab.dev",
						"token": "tok-trans",
					},
					"runtimeSpec": map[string]any{
						"variant":     "VARIANT_GPU",
						"accelerator": "G4",
						"shape":       "SHAPE_STANDARD",
					},
				},
			})
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	client := NewColabOneColabClient(
		func(context.Context) (string, error) { return "tok", nil },
		WithColabPublicAPIDomain(srv.URL),
		WithHTTPClient(srv.Client()),
		WithPublicAPIWaitTimeout(2*time.Second),
		WithPublicAPIWaitRetryDelay(time.Millisecond),
		WithPublicAPIMaxWaitPolls(2),
	)

	rt, err := client.CreatePublicRuntime(
		context.Background(),
		"r-trans-1",
		"req-trans-1",
		VariantGPU,
		AcceleratorG4,
		ResolvePublicAPIShape(AcceleratorG4, false),
		"proj-1",
	)
	if err != nil {
		t.Fatalf("expected transient :wait errors to retry on same operation, got %v", err)
	}
	if postCount != 1 {
		t.Fatalf("expected single POST /v1beta/runtimes, got %d", postCount)
	}
	if waitCount != 3 {
		t.Fatalf("expected 3 :wait calls (2 transient retries + 1 success), got %d", waitCount)
	}
	if rt.ConnectionInfo.URL != "https://8080-m-s-trans1.prod.colab.dev" {
		t.Fatalf("unexpected runtime: %+v", rt)
	}
}

func TestCreatePublicRuntime_MarksCompletedLROFailureTerminalAndParsesRetryAfter(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodPost && r.URL.Path == "/v1beta/runtimes" && r.URL.Query().Get("runtimeId") == "r-unavail":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-unavail",
				"done": false,
			})
		case r.Method == http.MethodGet && r.URL.Path == "/v1/operations/op-unavail:wait":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-unavail",
				"done": true,
				"error": map[string]any{
					"code":    14, // UNAVAILABLE without explicit ACCELERATOR_UNAVAILABLE reason
					"message": "No G4 capacity available in pool",
				},
			})
		case r.Method == http.MethodPost && r.URL.Path == "/v1beta/runtimes" && r.URL.Query().Get("runtimeId") == "r-429":
			w.Header().Set("Retry-After", "25")
			w.WriteHeader(http.StatusTooManyRequests)
			_ = json.NewEncoder(w).Encode(map[string]any{
				"error": map[string]any{
					"code":    429,
					"status":  "RESOURCE_EXHAUSTED",
					"message": "Too many requests",
				},
			})
		case r.Method == http.MethodPost && r.URL.Path == "/v1beta/runtimes" && r.URL.Query().Get("runtimeId") == "r-503-gw":
			w.WriteHeader(http.StatusServiceUnavailable)
			_ = json.NewEncoder(w).Encode(map[string]any{
				"error": map[string]any{
					"code":    503,
					"status":  "UNAVAILABLE",
					"message": "Backend gateway overloaded",
				},
			})
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	client := NewColabOneColabClient(
		func(ctx context.Context) (string, error) { return "tok", nil },
		WithColabPublicAPIDomain(srv.URL),
		WithHTTPClient(srv.Client()),
	)

	_, err := client.CreatePublicRuntime(context.Background(), "r-unavail", "req-1", VariantGPU, AcceleratorG4, PublicAPIShapeStandard, "proj-1")
	if err == nil || !IsTerminalPublicOperationFailure(err) {
		t.Fatalf("expected completed LRO UNAVAILABLE error to be terminal, got %v", err)
	}

	_, err429 := client.CreatePublicRuntime(context.Background(), "r-429", "req-2", VariantGPU, AcceleratorG4, PublicAPIShapeStandard, "proj-1")
	if err429 == nil || PublicAPIRetryAfter(err429) != 25*time.Second {
		t.Fatalf("expected Retry-After=25s parsed from 429, got err=%v ra=%v", err429, PublicAPIRetryAfter(err429))
	}

	_, err503 := client.CreatePublicRuntime(context.Background(), "r-503-gw", "req-3", VariantGPU, AcceleratorG4, PublicAPIShapeStandard, "proj-1")
	if err503 == nil || IsTerminalPublicOperationFailure(err503) {
		t.Fatalf("expected direct HTTP 503 gateway error to remain non-terminal (preserve requestId), got %v", err503)
	}
}

func TestCreatePublicRuntime_IncompleteOperationResponseFallsBackToGet(t *testing.T) {
	getHits := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodPost && r.URL.Path == "/v1beta/runtimes":
			// Operation completes immediately with name + URL, but missing Token.
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "operations/op-partial",
				"done": true,
				"response": map[string]any{
					"name": "runtimes/r-partial-1",
					"connectionInfo": map[string]any{
						"url":   "https://8080-m-s-partial.prod.colab.dev",
						"token": "",
					},
				},
			})
		case r.Method == http.MethodGet && r.URL.Path == "/v1beta/runtimes/r-partial-1":
			getHits++
			_ = json.NewEncoder(w).Encode(map[string]any{
				"name": "runtimes/r-partial-1",
				"connectionInfo": map[string]any{
					"endpoint":   "m-s-partial",
					"url":        "https://8080-m-s-partial.prod.colab.dev",
					"token":      "complete-proxy-token",
					"expireTime": time.Now().UTC().Add(time.Hour).Format(time.RFC3339),
				},
				"runtimeSpec": map[string]any{
					"variant":     "VARIANT_GPU",
					"accelerator": "L4",
					"shape":       "SHAPE_STANDARD",
				},
			})
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	client := NewColabOneColabClient(
		func(ctx context.Context) (string, error) { return "tok-pub", nil },
		WithHTTPClient(srv.Client()),
		WithColabPublicAPIDomain(srv.URL),
		WithPublicAPIWaitTimeout(2*time.Second),
	)

	rt, err := client.CreatePublicRuntime(context.Background(), "r-partial-1", "req-partial", "GPU", "L4", PublicAPIShapeStandard, "qp-1")
	if err != nil {
		t.Fatalf("CreatePublicRuntime failed: %v", err)
	}
	if getHits != 1 {
		t.Fatalf("expected fallback GetPublicRuntime to be called once, got %d", getHits)
	}
	if rt.ConnectionInfo.URL != "https://8080-m-s-partial.prod.colab.dev" || rt.ConnectionInfo.Token != "complete-proxy-token" {
		t.Fatalf("unexpected connectionInfo after GetPublicRuntime fallback: %+v", rt.ConnectionInfo)
	}
}
