package outboundlog

import (
	"crypto/tls"
	"net/http/httptrace"
	"sync"
	"time"
)

// ColabOneHTTPTrace contains timing only, never peer addresses or credentials.
// Missing fields mean a phase was not observed (for example on a reused
// connection or a custom transport). In-flight phases are timed up to return.
// Concurrent connection attempts form a wall-clock window, not a sum of work.
// If Transport retries internally, timings describe its latest attempt.
type ColabOneHTTPTrace struct {
	Phase            string `json:"phase"`
	Attempts         int    `json:"attempts,omitempty"`
	ConnectionReused *bool  `json:"connection_reused,omitempty"`
	ConnectionMs     *int64 `json:"connection_ms,omitempty"`
	DNSMs            *int64 `json:"dns_ms,omitempty"`
	ConnectMs        *int64 `json:"connect_ms,omitempty"`
	TLSMs            *int64 `json:"tls_ms,omitempty"`
	WriteRequestMs   *int64 `json:"write_request_ms,omitempty"`
	WaitResponseMs   *int64 `json:"wait_response_ms,omitempty"`
}

type colabOneTraceSpan struct {
	start  time.Time
	end    time.Time
	active int
}

func (s *colabOneTraceSpan) begin(now time.Time) {
	if s.start.IsZero() {
		s.start = now
	}
	s.end = time.Time{}
	s.active++
}

func (s *colabOneTraceSpan) finish(now time.Time) {
	if s.active > 0 {
		s.active--
	}
	if s.active == 0 {
		s.end = now
	}
}

func (s colabOneTraceSpan) milliseconds(now time.Time) *int64 {
	if s.start.IsZero() {
		return nil
	}
	end := s.end
	if end.IsZero() || end.After(now) {
		end = now
	}
	ms := max(int64(0), end.Sub(s.start).Milliseconds())
	return &ms
}

type colabOneRequestTrace struct {
	mu         sync.Mutex
	now        func() time.Time
	connection colabOneTraceSpan
	dns        colabOneTraceSpan
	connect    colabOneTraceSpan
	tls        colabOneTraceSpan
	write      colabOneTraceSpan
	wait       colabOneTraceSpan
	reused     *bool
	firstByte  bool
	attempts   int
}

func (t *colabOneRequestTrace) hooks() *httptrace.ClientTrace {
	// Hooks can run concurrently, even after RoundTrip has returned.
	update := func(fn func(time.Time)) {
		t.mu.Lock()
		defer t.mu.Unlock()
		fn(t.now())
	}
	return &httptrace.ClientTrace{
		GetConn: func(string) {
			update(func(now time.Time) {
				t.attempts++
				t.connection = colabOneTraceSpan{}
				t.dns, t.connect, t.tls = colabOneTraceSpan{}, colabOneTraceSpan{}, colabOneTraceSpan{}
				t.write, t.wait = colabOneTraceSpan{}, colabOneTraceSpan{}
				t.reused, t.firstByte = nil, false
				t.connection.begin(now)
			})
		},
		DNSStart: func(httptrace.DNSStartInfo) {
			update(func(now time.Time) {
				if t.reused == nil {
					t.dns.begin(now)
				}
			})
		},
		DNSDone: func(httptrace.DNSDoneInfo) {
			update(func(now time.Time) {
				if t.reused == nil {
					t.dns.finish(now)
				}
			})
		},
		ConnectStart: func(string, string) {
			update(func(now time.Time) {
				if t.reused == nil {
					t.connect.begin(now)
				}
			})
		},
		ConnectDone: func(string, string, error) {
			update(func(now time.Time) {
				if t.reused == nil {
					t.connect.finish(now)
				}
			})
		},
		TLSHandshakeStart: func() {
			update(func(now time.Time) {
				if t.reused == nil {
					t.tls.begin(now)
				}
			})
		},
		TLSHandshakeDone: func(tls.ConnectionState, error) {
			update(func(now time.Time) {
				if t.reused == nil {
					t.tls.finish(now)
				}
			})
		},
		GotConn: func(info httptrace.GotConnInfo) {
			update(func(now time.Time) {
				t.connection.end = now
				reused := info.Reused
				t.reused = &reused
				t.write.begin(now)
			})
		},
		WroteRequest: func(info httptrace.WroteRequestInfo) {
			update(func(now time.Time) {
				t.write.end = now
				if info.Err == nil {
					t.wait.begin(now)
					if t.firstByte {
						t.wait.end = now
					}
				}
			})
		},
		GotFirstResponseByte: func() {
			update(func(now time.Time) {
				t.firstByte = true
				t.wait.end = now
			})
		},
	}
}

func (t *colabOneRequestTrace) snapshot(now time.Time, receivedHeaders bool) *ColabOneHTTPTrace {
	t.mu.Lock()
	defer t.mu.Unlock()
	phase := "unknown"
	switch {
	case receivedHeaders:
		phase = "response_headers"
	case t.firstByte:
		phase = "read_response_headers"
	case !t.wait.start.IsZero():
		phase = "wait_response"
	case !t.write.start.IsZero():
		phase = "write_request"
	case !t.tls.start.IsZero():
		phase = "tls_handshake"
	case !t.connect.start.IsZero():
		phase = "connect"
	case !t.dns.start.IsZero():
		phase = "dns"
	case !t.connection.start.IsZero():
		phase = "get_connection"
	}
	// A speculative dial can finish after an idle connection was selected.
	// Limit connection phase windows to the actual connection acquisition.
	connectionEnd := now
	if !t.connection.end.IsZero() {
		connectionEnd = t.connection.end
	}
	return colabOneSanitizeHTTPTrace(&ColabOneHTTPTrace{
		Phase: phase, Attempts: t.attempts, ConnectionReused: t.reused,
		ConnectionMs:   t.connection.milliseconds(now),
		DNSMs:          t.dns.milliseconds(connectionEnd),
		ConnectMs:      t.connect.milliseconds(connectionEnd),
		TLSMs:          t.tls.milliseconds(connectionEnd),
		WriteRequestMs: t.write.milliseconds(now),
		WaitResponseMs: t.wait.milliseconds(now),
	})
}

func colabOneSanitizeHTTPTrace(src *ColabOneHTTPTrace) *ColabOneHTTPTrace {
	if src == nil {
		return nil
	}
	out := *src
	out.Attempts = max(0, out.Attempts)
	switch out.Phase {
	case "unknown", "get_connection", "dns", "connect", "tls_handshake", "write_request", "wait_response", "read_response_headers", "response_headers":
	default:
		out.Phase = "unknown"
	}
	if src.ConnectionReused != nil {
		reused := *src.ConnectionReused
		out.ConnectionReused = &reused
	}
	for _, field := range []**int64{&out.ConnectionMs, &out.DNSMs, &out.ConnectMs, &out.TLSMs, &out.WriteRequestMs, &out.WaitResponseMs} {
		if *field != nil {
			ms := max(int64(0), **field)
			*field = &ms
		}
	}
	return &out
}
