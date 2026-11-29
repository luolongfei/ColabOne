package aiprovider

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/binary"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"net/url"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestColabOneAIProxyPinsConnectAuthorityAndPreservesTLSIdentity(t *testing.T) {
	for _, secureProxy := range []bool{false, true} {
		t.Run(fmt.Sprintf("https_proxy=%v", secureProxy), func(t *testing.T) {
			target := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Host != "example.com" {
					t.Errorf("target Host was rewritten: %q", r.Host)
				}
				_, _ = io.WriteString(w, "verified origin")
			}))
			target.EnableHTTP2 = true
			target.StartTLS()
			defer target.Close()

			authorities := make(chan string, 4)
			proxyHandler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != http.MethodConnect {
					http.Error(w, "CONNECT required", http.StatusBadRequest)
					return
				}
				authorities <- r.Host
				upstream, err := net.Dial("tcp", target.Listener.Addr().String())
				if err != nil {
					t.Error(err)
					http.Error(w, "test upstream unavailable", http.StatusBadGateway)
					return
				}
				conn, buffer, err := w.(http.Hijacker).Hijack()
				if err != nil {
					upstream.Close()
					t.Error(err)
					return
				}
				_, _ = buffer.WriteString("HTTP/1.1 200 Connection Established\r\n\r\n")
				_ = buffer.Flush()
				go func() {
					_, _ = io.Copy(upstream, buffer)
					upstream.Close()
					conn.Close()
				}()
				go func() {
					_, _ = io.Copy(conn, upstream)
					upstream.Close()
					conn.Close()
				}()
			})
			proxy := httptest.NewUnstartedServer(proxyHandler)
			if secureProxy {
				proxy.StartTLS()
			} else {
				proxy.Start()
			}
			defer proxy.Close()
			proxyURL, _ := url.Parse(proxy.URL)
			roots := x509.NewCertPool()
			roots.AddCert(target.Certificate())
			if secureProxy {
				roots.AddCert(proxy.Certificate())
			}
			base := &http.Transport{
				Proxy:             http.ProxyURL(proxyURL),
				TLSClientConfig:   &tls.Config{RootCAs: roots},
				ForceAttemptHTTP2: true,
			}
			guard := colabOneAIGuardedTransport(base)
			defer guard.CloseIdleConnections()
			guard.lookup = func(context.Context, string, string) ([]netip.Addr, error) {
				return []netip.Addr{netip.MustParseAddr("8.8.8.8")}, nil
			}
			client := &http.Client{Transport: guard, Timeout: 5 * time.Second}
			resp, err := client.Get("https://example.com/image.png")
			if err != nil {
				t.Fatal(err)
			}
			data, err := io.ReadAll(resp.Body)
			resp.Body.Close()
			if err != nil || string(data) != "verified origin" {
				t.Fatalf("unexpected proxy response: %q, %v", data, err)
			}
			if resp.ProtoMajor != 2 {
				t.Fatalf("expected HTTP/2 target, got %s", resp.Proto)
			}
			if authority := <-authorities; authority != "8.8.8.8:443" {
				t.Fatalf("proxy resolved original DNS name instead of pinned IP: %q", authority)
			}
			if resp.Request.URL.Host != "example.com" || base.TLSClientConfig.ServerName != "" {
				t.Fatal("mutated original request identity or caller TLS configuration")
			}
		})
	}
}

func TestColabOneAISOCKSProxyReceivesNumericTarget(t *testing.T) {
	target := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, "socks origin")
	}))
	defer target.Close()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	addresses := make(chan string, 1)
	proxyErrors := make(chan error, 1)
	go func() {
		conn, err := listener.Accept()
		if err != nil {
			proxyErrors <- err
			return
		}
		defer conn.Close()
		conn.SetDeadline(time.Now().Add(5 * time.Second))
		header := make([]byte, 2)
		if _, err := io.ReadFull(conn, header); err != nil {
			proxyErrors <- err
			return
		}
		methods := make([]byte, int(header[1]))
		if _, err := io.ReadFull(conn, methods); err != nil {
			proxyErrors <- err
			return
		}
		_, _ = conn.Write([]byte{5, 0})
		request := make([]byte, 10)
		if _, err := io.ReadFull(conn, request); err != nil {
			proxyErrors <- err
			return
		}
		if request[0] != 5 || request[1] != 1 || request[3] != 1 {
			proxyErrors <- fmt.Errorf("expected SOCKS numeric IPv4 target, got %v", request)
			return
		}
		addresses <- net.JoinHostPort(net.IP(request[4:8]).String(), fmt.Sprintf("%d", binary.BigEndian.Uint16(request[8:])))
		upstream, err := net.Dial("tcp", target.Listener.Addr().String())
		if err != nil {
			proxyErrors <- err
			return
		}
		defer upstream.Close()
		_, _ = conn.Write([]byte{5, 0, 0, 1, 127, 0, 0, 1, 0, 0})
		go func() { _, _ = io.Copy(upstream, conn); upstream.Close() }()
		_, _ = io.Copy(conn, upstream)
	}()
	proxyURL, _ := url.Parse("socks5h://" + listener.Addr().String())
	roots := x509.NewCertPool()
	roots.AddCert(target.Certificate())
	guard := colabOneAIGuardedTransport(&http.Transport{
		Proxy:           http.ProxyURL(proxyURL),
		TLSClientConfig: &tls.Config{RootCAs: roots},
	})
	defer guard.CloseIdleConnections()
	guard.lookup = func(context.Context, string, string) ([]netip.Addr, error) {
		return []netip.Addr{netip.MustParseAddr("8.8.8.8")}, nil
	}
	client := &http.Client{Transport: guard, Timeout: 5 * time.Second}
	resp, err := client.Get("https://example.com/image.png")
	if err != nil {
		select {
		case proxyErr := <-proxyErrors:
			t.Fatalf("SOCKS request failed: %v (%v)", err, proxyErr)
		default:
			t.Fatal(err)
		}
	}
	data, err := io.ReadAll(resp.Body)
	resp.Body.Close()
	if err != nil || string(data) != "socks origin" {
		t.Fatalf("unexpected SOCKS response: %q, %v", data, err)
	}
	if address := <-addresses; address != "8.8.8.8:443" {
		t.Fatalf("SOCKS target not pinned: %q", address)
	}
}

func TestColabOneAIProxyRejectsPrivateDNSWithoutConnecting(t *testing.T) {
	connected := false
	proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		connected = true
		http.Error(w, "unexpected", http.StatusInternalServerError)
	}))
	defer proxy.Close()
	proxyURL, _ := url.Parse(proxy.URL)
	guard := colabOneAIGuardedTransport(&http.Transport{Proxy: http.ProxyURL(proxyURL)})
	defer guard.CloseIdleConnections()
	guard.lookup = func(context.Context, string, string) ([]netip.Addr, error) {
		return []netip.Addr{netip.MustParseAddr("127.0.0.1")}, nil
	}
	client := &http.Client{Transport: guard, Timeout: time.Second}
	if _, err := client.Get("https://untrusted.example/image.png"); err == nil {
		t.Fatal("private DNS target accepted through proxy")
	}
	if connected {
		t.Fatal("connected to proxy before validating target")
	}
}

func TestColabOneAIProxyRetriesOnlyBeforeRequestConnection(t *testing.T) {
	for _, tc := range []struct {
		name                          string
		replayable, failAfterConnect  bool
		wantConnections, wantRequests int
		wantError                     bool
	}{
		{"fallback_after_connect_failure", true, false, 2, 1, false},
		{"streaming_body_not_replayed", false, false, 1, 0, true},
		{"billable_request_not_replayed", true, true, 1, 1, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var requests atomic.Int32
			target := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				requests.Add(1)
				body, _ := io.ReadAll(r.Body)
				if string(body) != "paid image generation" {
					t.Errorf("request body not preserved: %q", body)
				}
				if tc.failAfterConnect {
					conn, _, err := w.(http.Hijacker).Hijack()
					if err != nil {
						t.Error(err)
						return
					}
					conn.Close()
					return
				}
				_, _ = io.WriteString(w, "completed")
			}))
			defer target.Close()
			connections := make(chan string, 4)
			proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				connections <- r.Host
				if !tc.failAfterConnect && r.Host == "[2001:4860:4860::8888]:443" {
					http.Error(w, "proxy has no IPv6 route", http.StatusBadGateway)
					return
				}
				upstream, err := net.Dial("tcp", target.Listener.Addr().String())
				if err != nil {
					t.Error(err)
					http.Error(w, "upstream unavailable", http.StatusBadGateway)
					return
				}
				conn, buffer, err := w.(http.Hijacker).Hijack()
				if err != nil {
					upstream.Close()
					t.Error(err)
					return
				}
				_, _ = buffer.WriteString("HTTP/1.1 200 Connection Established\r\n\r\n")
				_ = buffer.Flush()
				go func() { _, _ = io.Copy(upstream, buffer); upstream.Close(); conn.Close() }()
				go func() { _, _ = io.Copy(conn, upstream); upstream.Close(); conn.Close() }()
			}))
			defer proxy.Close()
			proxyURL, _ := url.Parse(proxy.URL)
			roots := x509.NewCertPool()
			roots.AddCert(target.Certificate())
			guard := colabOneAIGuardedTransport(&http.Transport{
				Proxy:           http.ProxyURL(proxyURL),
				TLSClientConfig: &tls.Config{RootCAs: roots},
			})
			defer guard.CloseIdleConnections()
			guard.lookup = func(context.Context, string, string) ([]netip.Addr, error) {
				return []netip.Addr{netip.MustParseAddr("2001:4860:4860::8888"), netip.MustParseAddr("8.8.8.8")}, nil
			}
			var body io.Reader = strings.NewReader("paid image generation")
			if !tc.replayable {
				body = io.NopCloser(body)
			}
			req, _ := http.NewRequest(http.MethodPost, "https://example.com/images/generations", body)
			client := &http.Client{Transport: guard, Timeout: 5 * time.Second}
			resp, err := client.Do(req)
			if resp != nil {
				_, _ = io.Copy(io.Discard, resp.Body)
				resp.Body.Close()
			}
			if (err != nil) != tc.wantError {
				t.Fatalf("unexpected result: error=%v", err)
			}
			if len(connections) != tc.wantConnections || int(requests.Load()) != tc.wantRequests {
				t.Fatalf("connections=%d requests=%d; want connections=%d requests=%d", len(connections), requests.Load(), tc.wantConnections, tc.wantRequests)
			}
			if first := <-connections; first != "[2001:4860:4860::8888]:443" {
				t.Fatalf("first CONNECT target=%q", first)
			}
			if tc.wantConnections == 2 {
				if second := <-connections; second != "8.8.8.8:443" {
					t.Fatalf("fallback CONNECT target=%q", second)
				}
			}
		})
	}
}
