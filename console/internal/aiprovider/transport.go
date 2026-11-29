package aiprovider

import (
	"context"
	"crypto/tls"
	"errors"
	"net"
	"net/http"
	"net/http/httptrace"
	"net/netip"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

var (
	colabOneAITransportOnce sync.Once
	colabOneAITransport     http.RoundTripper
)

type colabOneAIGuardedRoundTripper struct {
	base    *http.Transport
	direct  *http.Transport
	lookup  func(context.Context, string, string) ([]netip.Addr, error)
	mu      sync.Mutex
	proxied map[string]*http.Transport
}

// colabOneAIProviderTransport guards actual connections, not only URL text. An
// explicitly injected custom RoundTripper remains an application-owned transport.
func colabOneAIProviderTransport(base http.RoundTripper) http.RoundTripper {
	if base == nil {
		colabOneAITransportOnce.Do(func() {
			if transport, ok := http.DefaultTransport.(*http.Transport); ok {
				colabOneAITransport = colabOneAIGuardedTransport(transport)
			} else {
				colabOneAITransport = colabOneAIGuardedTransport(&http.Transport{})
			}
		})
		return colabOneAITransport
	}
	if transport, ok := base.(*http.Transport); ok {
		return colabOneAIGuardedTransport(transport)
	}
	return base
}

func colabOneAIGuardedTransport(base *http.Transport) *colabOneAIGuardedRoundTripper {
	guard := &colabOneAIGuardedRoundTripper{
		base:    base.Clone(),
		direct:  base.Clone(),
		lookup:  net.DefaultResolver.LookupNetIP,
		proxied: make(map[string]*http.Transport),
	}
	dialer := &net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}
	guard.direct.Proxy = nil
	guard.direct.DialContext = func(ctx context.Context, network, address string) (net.Conn, error) {
		return colabOneAIDialContext(ctx, network, address, guard.lookup, dialer.DialContext)
	}
	guard.direct.DialTLS = nil
	guard.direct.DialTLSContext = nil
	return guard
}

func (guard *colabOneAIGuardedRoundTripper) RoundTrip(req *http.Request) (*http.Response, error) {
	if req == nil || req.URL == nil {
		return nil, errors.New("外部 AI 服务请求地址无效")
	}
	var selected *url.URL
	if guard.base.Proxy != nil {
		var err error
		selected, err = guard.base.Proxy(req)
		if err != nil {
			return nil, errors.New("无法读取外部 AI 服务的代理配置")
		}
	}
	if selected == nil {
		return guard.direct.RoundTrip(req)
	}
	addresses, err := colabOneAIResolveAddresses(req.Context(), req.URL.Hostname(), guard.lookup)
	if err != nil {
		return nil, err
	}
	port := req.URL.Port()
	if port == "" {
		port = "80"
		if req.URL.Scheme == "https" {
			port = "443"
		}
	}
	// Pin the CONNECT/SOCKS authority itself. Merely checking DNS before asking a
	// proxy to resolve the hostname would leave a second DNS resolution unguarded.
	var lastErr error
	for index, address := range addresses {
		if err := req.Context().Err(); err != nil {
			return nil, err
		}
		pinnedAuthority := net.JoinHostPort(address.Unmap().String(), port)
		var gotConnection atomic.Bool
		trace := &httptrace.ClientTrace{
			GotConn: func(httptrace.GotConnInfo) { gotConnection.Store(true) },
		}
		pinned := req.Clone(httptrace.WithClientTrace(req.Context(), trace))
		pinned.URL.Host = pinnedAuthority
		if pinned.Host == "" {
			pinned.Host = req.URL.Host
		}
		if index > 0 && req.Body != nil && req.Body != http.NoBody {
			if req.GetBody == nil {
				return nil, lastErr
			}
			var bodyErr error
			pinned.Body, bodyErr = req.GetBody()
			if bodyErr != nil {
				return nil, bodyErr
			}
		}
		transport := guard.proxyTransport(req.URL, pinnedAuthority, selected)
		resp, err := transport.RoundTrip(pinned)
		if resp != nil {
			resp.Request = req
		}
		if err == nil || gotConnection.Load() || resp != nil {
			// Once a connection is handed to the request, the upstream may have
			// accepted a billable POST. Never replay it to try another address.
			return resp, err
		}
		lastErr = err
	}
	return nil, lastErr
}

func (guard *colabOneAIGuardedRoundTripper) proxyTransport(origin *url.URL, authority string, proxy *url.URL) *http.Transport {
	key := origin.Scheme + "\x00" + origin.Host + "\x00" + authority + "\x00" + proxy.String()
	guard.mu.Lock()
	defer guard.mu.Unlock()
	if transport := guard.proxied[key]; transport != nil {
		return transport
	}
	transport := guard.base.Clone()
	proxyCopy := *proxy
	transport.Proxy = func(*http.Request) (*url.URL, error) { return &proxyCopy, nil }
	dialer := &net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}
	// The proxy endpoint was chosen by the user, and can be a local or private
	// proxy. Only this trusted first hop is exempt from the target address guard.
	transport.DialContext = dialer.DialContext
	transport.DialTLS = nil
	transport.DialTLSContext = nil
	if transport.TLSClientConfig == nil {
		transport.TLSClientConfig = &tls.Config{}
	} else {
		transport.TLSClientConfig = transport.TLSClientConfig.Clone()
	}
	transport.TLSClientConfig.ServerName = origin.Hostname()
	if proxy.Scheme == "https" {
		// net/http otherwise applies the target ServerName to the outer proxy TLS
		// handshake as well. The proxy and the nested origin must be verified
		// independently using their respective DNS names.
		transport.DialTLSContext = func(ctx context.Context, network, address string) (net.Conn, error) {
			conn, err := dialer.DialContext(ctx, network, address)
			if err != nil {
				return nil, err
			}
			config := transport.TLSClientConfig.Clone()
			config.ServerName = proxyCopy.Hostname()
			config.NextProtos = []string{"http/1.1"}
			tlsConn := tls.Client(conn, config)
			if transport.TLSHandshakeTimeout > 0 {
				var cancel context.CancelFunc
				ctx, cancel = context.WithTimeout(ctx, transport.TLSHandshakeTimeout)
				defer cancel()
			}
			if err := tlsConn.HandshakeContext(ctx); err != nil {
				conn.Close()
				return nil, err
			}
			return tlsConn, nil
		}
	}
	// Bound pools even when a CDN rotates hostnames or addresses. Closing idle
	// connections also prevents in-flight requests from leaving an orphan pool.
	if len(guard.proxied) >= 64 {
		for evictedKey, evicted := range guard.proxied {
			delete(guard.proxied, evictedKey)
			evicted.CloseIdleConnections()
			break
		}
	}
	guard.proxied[key] = transport
	return transport
}

func (guard *colabOneAIGuardedRoundTripper) CloseIdleConnections() {
	guard.direct.CloseIdleConnections()
	guard.mu.Lock()
	defer guard.mu.Unlock()
	for _, transport := range guard.proxied {
		transport.CloseIdleConnections()
	}
}

func colabOneAIPublicAddress(address netip.Addr) bool {
	if !address.IsValid() || address.Zone() != "" {
		return false
	}
	address = address.Unmap()
	if !address.IsGlobalUnicast() || address.IsPrivate() || address.IsLoopback() {
		return false
	}
	for _, prefix := range colabOneAINonGlobalPrefixes {
		if prefix.Contains(address) {
			return false
		}
	}
	return true
}

func colabOneAILoopbackHost(host string) bool {
	switch strings.ToLower(strings.TrimSuffix(host, ".")) {
	case "localhost", "127.0.0.1", "::1":
		return true
	default:
		return false
	}
}

func colabOneAIResolveAddresses(ctx context.Context, host string, lookup func(context.Context, string, string) ([]netip.Addr, error)) ([]netip.Addr, error) {
	allowLoopback := colabOneAILoopbackHost(host)
	var addresses []netip.Addr
	if address, parseErr := netip.ParseAddr(host); parseErr == nil {
		addresses = []netip.Addr{address}
	} else {
		var err error
		addresses, err = lookup(ctx, "ip", host)
		if err != nil {
			return nil, err
		}
	}
	if len(addresses) == 0 {
		return nil, errors.New("外部 AI 服务地址没有可用的解析结果")
	}
	for _, address := range addresses {
		if allowLoopback {
			if address.Zone() != "" || !address.Unmap().IsLoopback() {
				return nil, errors.New("本机 API 地址解析到了非本机网络")
			}
		} else if !colabOneAIPublicAddress(address) {
			return nil, errors.New("外部 AI 服务地址解析到了内网或保留网段")
		}
	}
	return addresses, nil
}

// Resolution is performed exactly once, every answer is checked before dialing,
// and only the selected numeric address is handed to net.Dialer.
func colabOneAIDialContext(
	ctx context.Context, network, address string,
	lookup func(context.Context, string, string) ([]netip.Addr, error),
	dial func(context.Context, string, string) (net.Conn, error),
) (net.Conn, error) {
	host, port, err := net.SplitHostPort(address)
	if err != nil || host == "" || port == "" {
		return nil, errors.New("外部 AI 服务网络地址无效")
	}
	addresses, err := colabOneAIResolveAddresses(ctx, host, lookup)
	if err != nil {
		return nil, err
	}
	var lastErr error
	for _, address := range addresses {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		conn, err := dial(ctx, network, net.JoinHostPort(address.Unmap().String(), port))
		if err == nil {
			return conn, nil
		}
		lastErr = err
	}
	return nil, lastErr
}
