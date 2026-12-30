package notifier

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/assignproxy"
	"github.com/luolongfei/ColabOne/console/internal/outboundlog"
)

type colabOneForbidPrivateEndpointsKey struct{}

// colabOneWithForbidPrivateEndpoints marks ctx so remote channels block
// loopback, LAN, link-local, and non-global targets at both URL validation
// and TCP/DNS dial time (used for guest workflow share notifications).
func colabOneWithForbidPrivateEndpoints(ctx context.Context) context.Context {
	if ctx == nil {
		ctx = context.Background()
	}
	return context.WithValue(ctx, colabOneForbidPrivateEndpointsKey{}, true)
}

func colabOneForbidPrivateEndpointsFromCtx(ctx context.Context) bool {
	if ctx == nil {
		return false
	}
	v, _ := ctx.Value(colabOneForbidPrivateEndpointsKey{}).(bool)
	return v
}

var colabOneNotifierNonGlobalPrefixes = []netip.Prefix{
	netip.MustParsePrefix("0.0.0.0/8"),
	netip.MustParsePrefix("10.0.0.0/8"),
	netip.MustParsePrefix("100.64.0.0/10"),
	netip.MustParsePrefix("127.0.0.0/8"),
	netip.MustParsePrefix("169.254.0.0/16"),
	netip.MustParsePrefix("172.16.0.0/12"),
	netip.MustParsePrefix("192.0.0.0/24"),
	netip.MustParsePrefix("192.0.2.0/24"),
	netip.MustParsePrefix("192.168.0.0/16"),
	netip.MustParsePrefix("198.18.0.0/15"),
	netip.MustParsePrefix("198.51.100.0/24"),
	netip.MustParsePrefix("203.0.113.0/24"),
	netip.MustParsePrefix("224.0.0.0/4"),
	netip.MustParsePrefix("240.0.0.0/4"),
	netip.MustParsePrefix("::/128"),
	netip.MustParsePrefix("::1/128"),
	netip.MustParsePrefix("::ffff:0:0:0/96"),
	netip.MustParsePrefix("64:ff9b::/96"),
	netip.MustParsePrefix("64:ff9b:1::/48"),
	netip.MustParsePrefix("100::/64"),
	netip.MustParsePrefix("2001::/32"),
	netip.MustParsePrefix("2001:10::/28"),
	netip.MustParsePrefix("2001:20::/28"),
	netip.MustParsePrefix("2001:db8::/32"),
	netip.MustParsePrefix("2002::/16"),
	netip.MustParsePrefix("fc00::/7"),
	netip.MustParsePrefix("fe80::/10"),
	netip.MustParsePrefix("fec0::/10"),
	netip.MustParsePrefix("ff00::/8"),
}

func colabOneIsPublicNotificationIP(addr netip.Addr) bool {
	if !addr.IsValid() || addr.Zone() != "" {
		return false
	}
	addr = addr.Unmap()
	if addr.IsLoopback() ||
		addr.IsPrivate() ||
		addr.IsLinkLocalUnicast() ||
		addr.IsLinkLocalMulticast() ||
		addr.IsInterfaceLocalMulticast() ||
		addr.IsMulticast() ||
		addr.IsUnspecified() ||
		!addr.IsGlobalUnicast() {
		return false
	}
	for _, pfx := range colabOneNotifierNonGlobalPrefixes {
		if pfx.Contains(addr) {
			return false
		}
	}
	return true
}

func colabOneValidatePublicHost(host, label string) error {
	clean := strings.ToLower(strings.TrimSuffix(strings.TrimSpace(host), "."))
	clean = strings.TrimPrefix(strings.TrimSuffix(clean, "]"), "[")
	if clean == "" {
		return fmt.Errorf("%s缺少有效主机名", label)
	}
	if clean == "localhost" ||
		strings.HasSuffix(clean, ".localhost") ||
		strings.HasSuffix(clean, ".local") ||
		strings.HasSuffix(clean, ".internal") ||
		strings.HasSuffix(clean, ".lan") ||
		strings.HasSuffix(clean, ".home.arpa") {
		return fmt.Errorf("%s不允许使用本机或内网地址", label)
	}
	if addr, err := netip.ParseAddr(clean); err == nil {
		if !colabOneIsPublicNotificationIP(addr) {
			return fmt.Errorf("%s不允许使用本机或内网地址", label)
		}
		return nil
	}
	if !strings.ContainsRune(clean, '.') {
		return fmt.Errorf("%s不允许使用本机或内网地址", label)
	}
	return nil
}

func colabOneValidatePublicURL(rawURL, label string) error {
	trimmed := strings.TrimSpace(rawURL)
	if trimmed == "" {
		return nil
	}
	u, err := url.Parse(trimmed)
	if err != nil {
		return fmt.Errorf("%s格式不合法", label)
	}
	return colabOneValidatePublicHost(u.Hostname(), label)
}

func colabOneValidateGuestPublicConfig(cfg ColabOneNotificationConfig) error {
	if strings.TrimSpace(cfg.Bark.ServerURL) != "" {
		if err := colabOneValidatePublicURL(cfg.Bark.ServerURL, "Bark 服务器地址"); err != nil {
			return err
		}
	}
	if strings.TrimSpace(cfg.Bark.DeviceKey) != "" {
		targets, err := ParseBarkTargets(cfg.Bark.ServerURL, cfg.Bark.DeviceKey)
		if err != nil {
			return err
		}
		for _, tgt := range targets {
			if err := colabOneValidatePublicURL(tgt.ServerURL, "Bark 服务器地址"); err != nil {
				return err
			}
		}
	}
	if strings.TrimSpace(cfg.Telegram.APIBaseURL) != "" {
		if err := colabOneValidatePublicURL(cfg.Telegram.APIBaseURL, "Telegram API 地址"); err != nil {
			return err
		}
	}
	if strings.TrimSpace(cfg.Telegram.ProxyURL) != "" {
		spec, err := assignproxy.ParseAssignProxy(cfg.Telegram.ProxyURL)
		if err != nil {
			return err
		}
		if spec != nil {
			if err := colabOneValidatePublicHost(spec.Host, "Telegram 代理地址"); err != nil {
				return err
			}
		}
	}
	if strings.TrimSpace(cfg.Email.SMTPHost) != "" {
		if err := colabOneValidatePublicHost(cfg.Email.SMTPHost, "SMTP 服务器地址"); err != nil {
			return err
		}
	}
	return nil
}

func colabOneResolvePublicNotificationIPs(
	ctx context.Context,
	host string,
	label string,
) ([]netip.Addr, error) {
	if err := colabOneValidatePublicHost(host, label); err != nil {
		return nil, err
	}
	clean := strings.TrimPrefix(strings.TrimSuffix(strings.TrimSpace(host), "]"), "[")
	if addr, err := netip.ParseAddr(clean); err == nil {
		if !colabOneIsPublicNotificationIP(addr) {
			return nil, fmt.Errorf("%s不允许使用本机或内网地址", label)
		}
		return []netip.Addr{addr.Unmap()}, nil
	}
	addrs, err := net.DefaultResolver.LookupNetIP(ctx, "ip", clean)
	if err != nil {
		return nil, err
	}
	if len(addrs) == 0 {
		return nil, fmt.Errorf("%s没有可用的解析结果", label)
	}
	out := make([]netip.Addr, 0, len(addrs))
	for _, addr := range addrs {
		if !colabOneIsPublicNotificationIP(addr) {
			return nil, fmt.Errorf("%s解析到了本机或内网地址，已拒绝连接", label)
		}
		out = append(out, addr.Unmap())
	}
	return out, nil
}

func colabOneDialPublicContext(
	ctx context.Context,
	network string,
	address string,
	timeout time.Duration,
	label string,
) (net.Conn, error) {
	host, port, err := net.SplitHostPort(address)
	if err != nil || strings.TrimSpace(host) == "" || strings.TrimSpace(port) == "" {
		return nil, fmt.Errorf("%s网络地址无效", label)
	}
	addrs, err := colabOneResolvePublicNotificationIPs(ctx, host, label)
	if err != nil {
		return nil, err
	}
	if timeout <= 0 {
		timeout = 15 * time.Second
	}
	dialer := &net.Dialer{Timeout: timeout, KeepAlive: 30 * time.Second}
	var lastErr error
	for _, addr := range addrs {
		if ctx != nil && ctx.Err() != nil {
			return nil, ctx.Err()
		}
		conn, dialErr := dialer.DialContext(ctx, network, net.JoinHostPort(addr.String(), port))
		if dialErr == nil {
			return conn, nil
		}
		lastErr = dialErr
	}
	if lastErr == nil {
		lastErr = errors.New("连接失败")
	}
	return nil, lastErr
}

func colabOneExtractBaseTransportInfo(baseClient *http.Client) (*tls.Config, *outboundlog.ColabOneOutboundLogger, string) {
	var (
		tlsCfg       *tls.Config
		outLogger    *outboundlog.ColabOneOutboundLogger
		outComponent string
	)
	if baseClient != nil {
		rt := baseClient.Transport
		for depth := 0; depth < 8 && rt != nil; depth++ {
			if ot, ok := rt.(*outboundlog.ColabOneOutboundTransport); ok && ot != nil {
				if outLogger == nil && ot.Logger != nil {
					outLogger = ot.Logger
					outComponent = ot.Component
				}
				rt = ot.Base
				continue
			}
			break
		}
		if baseTr, ok := rt.(*http.Transport); ok && baseTr != nil && baseTr.TLSClientConfig != nil {
			tlsCfg = baseTr.TLSClientConfig.Clone()
		}
	}
	if tlsCfg == nil {
		tlsCfg = &tls.Config{MinVersion: tls.VersionTLS12}
	}
	return tlsCfg, outLogger, outComponent
}

func colabOneBuildPublicDirectHTTPClient(
	baseClient *http.Client,
	defaultComponent string,
	label string,
) (*http.Client, func()) {
	tlsCfg, outLogger, outComponent := colabOneExtractBaseTransportInfo(baseClient)
	timeout := 20 * time.Second
	if baseClient != nil && baseClient.Timeout > 0 {
		timeout = baseClient.Timeout
	}
	tr := &http.Transport{
		Proxy:                 nil,
		TLSClientConfig:       tlsCfg,
		TLSHandshakeTimeout:   15 * time.Second,
		ResponseHeaderTimeout: timeout,
		IdleConnTimeout:       15 * time.Second,
		MaxIdleConns:          4,
		DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
			return colabOneDialPublicContext(ctx, network, addr, 15*time.Second, label)
		},
	}
	var finalRT http.RoundTripper = tr
	if outLogger != nil {
		comp := outComponent
		if comp == "" {
			comp = defaultComponent
		}
		finalRT = outboundlog.WrapTransport(tr, outLogger, comp, "")
	}
	client := &http.Client{
		Transport:     finalRT,
		Timeout:       timeout,
		CheckRedirect: colabOneNoRedirect,
	}
	return client, tr.CloseIdleConnections
}
