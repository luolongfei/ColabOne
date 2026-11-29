package aiprovider

import (
	"context"
	"errors"
	"net"
	"net/http"
	"net/netip"
	"reflect"
	"testing"
)

func TestColabOneAIBaseURLPreservesEscapedPaths(t *testing.T) {
	for _, tc := range []struct{ input, want string }{
		{"https://api.example.com/tenant%20name/v1/", "https://api.example.com/tenant%20name/v1"},
		{"https://api.example.com/tenant%2Fname/v1", "https://api.example.com/tenant%2Fname/v1"},
		{"https://api.example.com/tenant%2f/", "https://api.example.com/tenant%2f"},
	} {
		got, err := ValidateColabOneProviderBaseURL(tc.input)
		if err != nil || got != tc.want {
			t.Fatalf("ValidateColabOneProviderBaseURL(%q) = %q, %v; want %q", tc.input, got, err, tc.want)
		}
	}
}

func TestColabOneAIImageDownloadsScopeLoopbackToProvider(t *testing.T) {
	for _, tc := range []struct {
		target, provider string
		allowed          bool
	}{
		{"https://cdn.example.com/image.png?sig=abc%2F123", "https://api.example.com/v1", true},
		{"http://127.0.0.1:1234/image.png", "https://api.example.com/v1", false},
		{"http://127.0.0.1:1234/image.png", "http://127.0.0.1:1234/v1", true},
		{"http://127.0.0.1:1235/image.png", "http://127.0.0.1:1234/v1", false},
		{"http://localhost:1234/image.png", "http://127.0.0.1:1234/v1", false},
		{"http://127.0.0.1:443/image.png", "https://127.0.0.1/v1", false},
		{"https://127.0.0.1:443/image.png", "https://127.0.0.1/v1", true},
		{"https://127.0.0.1/image.png", "", false},
		{"https://10.0.0.2/image.png", "https://10.0.0.2/v1", false},
	} {
		_, err := validateColabOneImageDownloadURLForProvider(tc.target, tc.provider)
		if (err == nil) != tc.allowed {
			t.Fatalf("image URL %q for provider %q: allowed=%v, error=%v", tc.target, tc.provider, tc.allowed, err)
		}
	}
	if _, err := ValidateColabOneImageDownloadURL("http://127.0.0.1:1234/image.png"); err == nil {
		t.Fatal("unscoped validator allowed loopback download")
	}
}

func TestColabOneAIDialPinsValidatedPublicDNSAnswers(t *testing.T) {
	var lookups, dialed []string
	lookup := func(_ context.Context, network, host string) ([]netip.Addr, error) {
		lookups = append(lookups, network+":"+host)
		return []netip.Addr{netip.MustParseAddr("8.8.8.8"), netip.MustParseAddr("1.1.1.1")}, nil
	}
	dial := func(_ context.Context, network, address string) (net.Conn, error) {
		dialed = append(dialed, network+":"+address)
		if len(dialed) == 1 {
			return nil, errors.New("first address unavailable")
		}
		conn, peer := net.Pipe()
		peer.Close()
		return conn, nil
	}
	conn, err := colabOneAIDialContext(context.Background(), "tcp", "api.example.com:443", lookup, dial)
	if err != nil {
		t.Fatal(err)
	}
	conn.Close()
	if !reflect.DeepEqual(lookups, []string{"ip:api.example.com"}) {
		t.Fatalf("unexpected lookups: %v", lookups)
	}
	if !reflect.DeepEqual(dialed, []string{"tcp:8.8.8.8:443", "tcp:1.1.1.1:443"}) {
		t.Fatalf("expected only validated numeric addresses to be dialed, got %v", dialed)
	}
}

func TestColabOneAIDialRejectsPrivateAndMixedDNSBeforeConnecting(t *testing.T) {
	for _, ip := range []string{"127.0.0.1", "10.0.0.1", "169.254.169.254", "100.64.0.1", "::1", "::ffff:192.168.1.1", "2001:db8::1"} {
		t.Run(ip, func(t *testing.T) {
			lookup := func(context.Context, string, string) ([]netip.Addr, error) {
				return []netip.Addr{netip.MustParseAddr("8.8.8.8"), netip.MustParseAddr(ip)}, nil
			}
			dial := func(context.Context, string, string) (net.Conn, error) {
				t.Fatal("dialed a mixed public/private DNS answer")
				return nil, nil
			}
			if _, err := colabOneAIDialContext(context.Background(), "tcp", "api.example.com:443", lookup, dial); err == nil {
				t.Fatal("expected private DNS answer rejection")
			}
		})
	}
}

func TestColabOneAIDialAllowsOnlyExplicitLoopbackHosts(t *testing.T) {
	cases := []struct {
		host, answer string
		allowed      bool
	}{
		{"localhost", "127.0.0.1", true},
		{"localhost", "::1", true},
		{"localhost", "8.8.8.8", false},
		{"api.example.com", "127.0.0.1", false},
		{"127.0.0.1", "", true},
		{"10.0.0.1", "", false},
	}
	for _, tc := range cases {
		dialed := false
		lookup := func(context.Context, string, string) ([]netip.Addr, error) {
			return []netip.Addr{netip.MustParseAddr(tc.answer)}, nil
		}
		dial := func(context.Context, string, string) (net.Conn, error) {
			dialed = true
			conn, peer := net.Pipe()
			peer.Close()
			return conn, nil
		}
		conn, err := colabOneAIDialContext(context.Background(), "tcp", net.JoinHostPort(tc.host, "1234"), lookup, dial)
		if conn != nil {
			conn.Close()
		}
		if (err == nil) != tc.allowed || dialed != tc.allowed {
			t.Fatalf("host=%q, answer=%q: dialed=%v, error=%v", tc.host, tc.answer, dialed, err)
		}
	}
}

type colabOneAIInjectedTransport struct{}

func (*colabOneAIInjectedTransport) RoundTrip(*http.Request) (*http.Response, error) {
	return nil, errors.New("injected transport")
}

func TestColabOneAITransportPreservesInjectedRoundTripper(t *testing.T) {
	injected := &colabOneAIInjectedTransport{}
	if got := colabOneAIProviderTransport(injected); got != injected {
		t.Fatal("replaced trusted injected transport")
	}
	if first, second := colabOneAIProviderTransport(nil), colabOneAIProviderTransport(nil); first != second {
		t.Fatal("default clients do not share a connection pool")
	}
}
