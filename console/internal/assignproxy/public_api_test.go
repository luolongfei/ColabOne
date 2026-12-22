package assignproxy

import (
	"errors"
	"net/url"
	"testing"
)

func TestPublicAPIAssignOnlyTransport_ValidateURL(t *testing.T) {
	spec, err := ParseAssignProxy("http://127.0.0.1:7890")
	if err != nil {
		t.Fatalf("ParseAssignProxy failed: %v", err)
	}
	tr, err := NewPublicAPIAssignOnlyTransport(spec, "https", "")
	if err != nil {
		t.Fatalf("NewPublicAPIAssignOnlyTransport failed: %v", err)
	}
	scheme, host := tr.AllowedOrigin()
	if scheme != "https" || host != "colaboratory.googleapis.com" {
		t.Fatalf("unexpected allowed origin (%q, %q)", scheme, host)
	}

	allowed := []string{
		"https://colaboratory.googleapis.com/v1beta/runtimes?runtimeId=r-123&requestId=req-1",
		"https://colaboratory.googleapis.com/v1beta/runtimes/r-abc-123",
		"https://colaboratory.googleapis.com/v1/operations/op-12345:wait?timeout=30s",
		"https://colaboratory.googleapis.com/v1/operations/op-12345",
	}
	for _, raw := range allowed {
		u, err := url.Parse(raw)
		if err != nil {
			t.Fatalf("parse %q: %v", raw, err)
		}
		if err := tr.ValidateURL(u); err != nil {
			t.Errorf("expected allowed URL %q, got error: %v", raw, err)
		}
	}

	forbidden := []string{
		"https://colab.research.google.com/tun/m/assign",
		"https://colaboratory.googleapis.com/tun/m/assign",
		"https://colaboratory.googleapis.com/v1beta/runtimes/r-123/extra",
		"https://colaboratory.googleapis.com/v1beta/runtimes/..",
		"https://colaboratory.googleapis.com/v1/operations/a/b:wait",
		"https://colaboratory.googleapis.com/v1/operations/..:wait",
		"http://colaboratory.googleapis.com/v1beta/runtimes",
		"https://evil.example.com/v1beta/runtimes",
		"https://colaboratory.googleapis.com:8443/v1beta/runtimes",
	}
	for _, raw := range forbidden {
		u, err := url.Parse(raw)
		if err != nil {
			t.Fatalf("parse %q: %v", raw, err)
		}
		err = tr.ValidateURL(u)
		if err == nil || !errors.Is(err, ErrForbiddenTarget) {
			t.Errorf("expected ErrForbiddenTarget for %q, got %v", raw, err)
		}
	}
}
