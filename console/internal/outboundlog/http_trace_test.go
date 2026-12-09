package outboundlog

import (
	"context"
	"crypto/tls"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"net/http/httptrace"
	"path/filepath"
	"sync"
	"testing"
	"time"
)

func TestColabOneHTTPTracePhaseTiming(t *testing.T) {
	now := time.Unix(100, 0)
	trace := &colabOneRequestTrace{now: func() time.Time { return now }}
	hooks := trace.hooks()
	advance := func() { now = now.Add(10 * time.Millisecond) }
	check := func(want string) *ColabOneHTTPTrace {
		t.Helper()
		got := trace.snapshot(now, false)
		if got.Phase != want {
			t.Fatalf("phase = %s, want %s", got.Phase, want)
		}
		return got
	}
	ms := func(value *int64, want int64) {
		t.Helper()
		if value == nil || *value != want {
			t.Fatalf("duration = %v, want %d", value, want)
		}
	}
	check("unknown")
	hooks.GetConn("unused.example:443")
	check("get_connection")
	hooks.DNSStart(httptrace.DNSStartInfo{})
	advance()
	ms(check("dns").DNSMs, 10)
	hooks.DNSDone(httptrace.DNSDoneInfo{})
	hooks.ConnectStart("tcp", "unused")
	advance()
	ms(check("connect").ConnectMs, 10)
	hooks.ConnectDone("tcp", "unused", nil)
	hooks.TLSHandshakeStart()
	advance()
	ms(check("tls_handshake").TLSMs, 10)
	hooks.TLSHandshakeDone(tls.ConnectionState{}, nil)
	hooks.GotConn(httptrace.GotConnInfo{})
	advance()
	ms(check("write_request").WriteRequestMs, 10)
	hooks.WroteRequest(httptrace.WroteRequestInfo{})
	advance()
	timedOut := check("wait_response")
	ms(timedOut.ConnectionMs, 30)
	ms(timedOut.WaitResponseMs, 10)
	if timedOut.ConnectionReused == nil || *timedOut.ConnectionReused {
		t.Fatal("fresh connection not identified")
	}
	advance()
	hooks.GotFirstResponseByte()
	ms(check("read_response_headers").WaitResponseMs, 20)
	if trace.snapshot(now, true).Phase != "response_headers" {
		t.Fatal("missing response headers phase")
	}
	ms(timedOut.WaitResponseMs, 10) // Later hooks cannot mutate a logged snapshot.

	// A transport retry must not report stale DNS/TLS data for its reused connection.
	hooks.GetConn("unused.example:443")
	hooks.GotConn(httptrace.GotConnInfo{Reused: true})
	reused := check("write_request")
	if reused.Attempts != 2 || reused.ConnectionReused == nil || !*reused.ConnectionReused || reused.DNSMs != nil || reused.TLSMs != nil {
		t.Fatalf("incorrect reused connection trace: %+v", reused)
	}
}

func TestColabOneHTTPTraceLogsRealTransportAndPreservesHooks(t *testing.T) {
	blocked := make(chan struct{})
	releaseBlocked := make(chan struct{})
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/blocked" {
			close(blocked)
			<-releaseBlocked
			return
		}
		_, _ = io.WriteString(w, "ok")
	}))
	defer server.Close()
	defer close(releaseBlocked)
	path := filepath.Join(t.TempDir(), "requests.log")
	logger := NewColabOneOutboundLogger(path, 0)
	defer logger.Close()
	client := WrapHTTPClient(server.Client(), logger, "colab", "")
	defer client.CloseIdleConnections()
	var mu sync.Mutex
	observed := 0
	ctx := httptrace.WithClientTrace(context.Background(), &httptrace.ClientTrace{
		GotConn: func(httptrace.GotConnInfo) { mu.Lock(); observed++; mu.Unlock() },
	})
	for i := 0; i < 2; i++ {
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, server.URL, nil)
		resp, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		_, _ = io.Copy(io.Discard, resp.Body)
		_ = resp.Body.Close()
	}
	requestCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	go func() { <-blocked; cancel() }()
	req, _ := http.NewRequestWithContext(requestCtx, http.MethodPost, server.URL+"/blocked", nil)
	if _, err := client.Do(req); !errors.Is(err, context.Canceled) {
		t.Fatalf("expected cancellation, got %v", err)
	}
	records := readJSONLRecords(t, path)
	if len(records) != 3 {
		t.Fatalf("records = %d", len(records))
	}
	fresh, reused, cancelled := records[0].HTTPTrace, records[1].HTTPTrace, records[2].HTTPTrace
	if fresh == nil || fresh.TLSMs == nil || fresh.ConnectMs == nil || fresh.Phase != "response_headers" {
		t.Fatalf("missing TLS connection trace: %+v", fresh)
	}
	if reused == nil || reused.ConnectionReused == nil || !*reused.ConnectionReused || reused.TLSMs != nil {
		t.Fatalf("invalid reuse trace: %+v", reused)
	}
	if cancelled == nil || cancelled.Phase != "wait_response" || cancelled.WaitResponseMs == nil || records[2].StatusCode != 0 {
		t.Fatalf("missing blocked response trace: %+v", cancelled)
	}
	mu.Lock()
	defer mu.Unlock()
	if observed != 3 {
		t.Fatalf("existing hooks called %d times", observed)
	}
}

func TestColabOneHTTPTraceConcurrentLateHooks(t *testing.T) {
	trace := &colabOneRequestTrace{now: time.Now}
	hooks := trace.hooks()
	hooks.GetConn("unused")
	hooks.ConnectStart("tcp", "unused-1")
	hooks.ConnectStart("tcp", "unused-2")
	hooks.ConnectDone("tcp", "unused-1", errors.New("failed"))
	if !trace.connect.end.IsZero() {
		t.Fatal("second connection attempt is still in flight")
	}
	var wg sync.WaitGroup
	for i := 0; i < 10; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			hooks.ConnectDone("tcp", "unused-2", nil)
			_ = trace.snapshot(time.Now(), false)
		}()
	}
	wg.Wait()
}
