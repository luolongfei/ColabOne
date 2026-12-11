import { describe, expect, it } from "vitest";
import {
  colabOneBuildAssignProxyUrl,
  colabOneHasAssignProxyDraft,
  colabOneParseAssignProxyInput,
  colabOneShouldAutoParseProxyPaste,
  createEmptyColabOneAssignProxyFields,
} from "./colabOneAssignProxy";

describe("colabOneParseAssignProxyInput", () => {
  it("parses user-provided host:port:user:pass with special characters in password", () => {
    const res = colabOneParseAssignProxyInput(
      "proxyus.rola.vip:2000:SYS427032ekh_1:$&iaau",
    );
    expect(res.ok).toBe(true);
    if (!res.ok) return;
    expect(res.schemeExplicit).toBe(false);
    expect(res.fields).toEqual({
      scheme: "http",
      host: "proxyus.rola.vip",
      port: "2000",
      username: "SYS427032ekh_1",
      password: "$&iaau",
    });

    const built = colabOneBuildAssignProxyUrl(res.fields);
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    expect(built.url).toBe(
      "http://SYS427032ekh_1:%24%26iaau@proxyus.rola.vip:2000",
    );
    expect(built.maskedUrl).toBe("http://proxyus.rola.vip:2000");

    // Round-trip canonical URL back into fields
    const reparsed = colabOneParseAssignProxyInput(built.url);
    expect(reparsed.ok).toBe(true);
    if (!reparsed.ok) return;
    expect(reparsed.schemeExplicit).toBe(true);
    expect(reparsed.fields).toEqual(res.fields);
  });

  it("preserves caller fallback scheme when pasted format has no scheme", () => {
    const res = colabOneParseAssignProxyInput(
      "proxyus.rola.vip:2000:SYS427032ekh_1:$&iaau",
      "socks5",
    );
    expect(res.ok).toBe(true);
    if (!res.ok) return;
    expect(res.schemeExplicit).toBe(false);
    expect(res.fields.scheme).toBe("socks5");
    expect(res.fields.host).toBe("proxyus.rola.vip");
    expect(res.fields.port).toBe("2000");
    expect(res.fields.username).toBe("SYS427032ekh_1");
    expect(res.fields.password).toBe("$&iaau");
  });

  it("parses host:port:user:pass when password contains colons or at-signs", () => {
    const withColons = colabOneParseAssignProxyInput(
      "proxyus.rola.vip:2000:user1:pa:ss:w0rd",
    );
    expect(withColons.ok).toBe(true);
    if (withColons.ok) {
      expect(withColons.fields).toEqual({
        scheme: "http",
        host: "proxyus.rola.vip",
        port: "2000",
        username: "user1",
        password: "pa:ss:w0rd",
      });
    }

    const withAt = colabOneParseAssignProxyInput(
      "proxyus.rola.vip:2000:user1:p@ss!word",
    );
    expect(withAt.ok).toBe(true);
    if (withAt.ok) {
      expect(withAt.fields).toEqual({
        scheme: "http",
        host: "proxyus.rola.vip",
        port: "2000",
        username: "user1",
        password: "p@ss!word",
      });
    }
  });

  it("parses standard URLs with schemes, credentials, special chars, IPv6, and IDNA", () => {
    const cases = [
      {
        raw: "http://127.0.0.1:7890",
        want: {
          scheme: "http",
          host: "127.0.0.1",
          port: "7890",
          username: "",
          password: "",
        },
      },
      {
        raw: "HTTPS://proxy.example.com:8443/",
        want: {
          scheme: "https",
          host: "proxy.example.com",
          port: "8443",
          username: "",
          password: "",
        },
      },
      {
        raw: "SOCKS5://alice:s3cr%40et@us.proxy.test:1080/",
        want: {
          scheme: "socks5",
          host: "us.proxy.test",
          port: "1080",
          username: "alice",
          password: "s3cr@et",
        },
      },
      {
        raw: "socks5h://user:p@ss#1?2@proxy.example.com:1080",
        want: {
          scheme: "socks5h",
          host: "proxy.example.com",
          port: "1080",
          username: "user",
          password: "p@ss#1?2",
        },
      },
      {
        raw: "socks://[::1]:1081",
        want: {
          scheme: "socks5",
          host: "::1",
          port: "1081",
          username: "",
          password: "",
        },
      },
      {
        raw: "http://alice:pw@[2001:db8::1]:8080",
        want: {
          scheme: "http",
          host: "2001:db8::1",
          port: "8080",
          username: "alice",
          password: "pw",
        },
      },
      {
        raw: "http://例子.测试:8080",
        want: {
          scheme: "http",
          host: "例子.测试",
          port: "8080",
          username: "",
          password: "",
        },
      },
      {
        raw: "socks5://proxyus.rola.vip:2000:SYS427032ekh_1:$&iaau",
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
      },
      {
        raw: "http://proxyus.rola.vip:2000@SYS427032ekh_1:$&iaau",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
      },
      {
        raw: "socks5://proxyus.rola.vip:2000:SYS427032ekh_1:p@ssword",
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "p@ssword",
        },
      },
      {
        raw: `socks5://${btoa("user:pass")}@127.0.0.1:1080`,
        want: {
          scheme: "socks5",
          host: "127.0.0.1",
          port: "1080",
          username: btoa("user:pass"),
          password: "",
        },
      },
    ];

    for (const tc of cases) {
      const res = colabOneParseAssignProxyInput(tc.raw);
      expect(res.ok, tc.raw).toBe(true);
      if (!res.ok) continue;
      expect(res.schemeExplicit, tc.raw).toBe(true);
      expect(res.fields, tc.raw).toEqual(tc.want);
    }
  });

  it("parses diverse no-scheme, provider, CLI, YAML, JSON, Surge, and base64 formats", () => {
    const cases: Array<{
      raw: string;
      want: ReturnType<typeof createEmptyColabOneAssignProxyFields>;
      explicit: boolean;
    }> = [
      {
        raw: "127.0.0.1:7890",
        want: {
          scheme: "http",
          host: "127.0.0.1",
          port: "7890",
          username: "",
          password: "",
        },
        explicit: false,
      },
      {
        raw: "[2001:db8::1]:2000:user:$&pass",
        want: {
          scheme: "http",
          host: "2001:db8::1",
          port: "2000",
          username: "user",
          password: "$&pass",
        },
        explicit: false,
      },
      {
        raw: "SYS427032ekh_1:$&iaau@proxyus.rola.vip:2000",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "proxyus.rola.vip:2000@SYS427032ekh_1:$&iaau",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "SYS427032ekh_1:$&iaau:proxyus.rola.vip:2000",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "socks5:proxyus.rola.vip:2000:SYS427032ekh_1:$&iaau",
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: "proxyus.rola.vip\t2000\tSYS427032ekh_1\t$&iaau",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "socks5 proxyus.rola.vip 2000 SYS427032ekh_1 $&iaau",
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: "proxyus.rola.vip|2000|SYS427032ekh_1|$&iaau",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "US-Rola = socks5, proxyus.rola.vip, 2000, SYS427032ekh_1, $&iaau",
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: "Proxy = http, 1.2.3.4, 8080, username=alice, password=secret",
        want: {
          scheme: "http",
          host: "1.2.3.4",
          port: "8080",
          username: "alice",
          password: "secret",
        },
        explicit: true,
      },
      {
        raw: `export HTTPS_PROXY="socks5://SYS427032ekh_1:%24%26iaau@proxyus.rola.vip:2000"`,
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: `curl -x proxyus.rola.vip:2000 -U 'SYS427032ekh_1:$&iaau' https://colab.research.google.com`,
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: `curl --socks5-hostname proxyus.rola.vip:2000 --proxy-user "u:p" https://example.com`,
        want: {
          scheme: "socks5h",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "u",
          password: "p",
        },
        explicit: true,
      },
      {
        raw: `{"protocol":"socks5","host":"proxyus.rola.vip","port":2000,"username":"SYS427032ekh_1","password":"$&iaau"}`,
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: `type: socks5\nserver: proxyus.rola.vip\nport: 2000\nusername: SYS427032ekh_1\npassword: $&iaau`,
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: `协议：SOCKS5\n代理地址：proxyus.rola.vip\n端口：2000\n用户名：SYS427032ekh_1\n密码：$&iaau`,
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: `协议: http 主机: proxyus.rola.vip 端口: 2000 用户名: SYS427032ekh_1 密码: $&iaau`,
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: `socks://${btoa("SYS427032ekh_1:$&iaau@proxyus.rola.vip:2000")}#RolaUS`,
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: `socks://${btoa("SYS427032ekh_1:$&iaau")}@proxyus.rola.vip:2000`,
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
      {
        raw: "123456:8080:proxyus.rola.vip:2000",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "123456",
          password: "8080",
        },
        explicit: false,
      },
      {
        raw: "alice:1234:1.2.3.4:8080",
        want: {
          scheme: "http",
          host: "1.2.3.4",
          port: "8080",
          username: "alice",
          password: "1234",
        },
        explicit: false,
      },
      {
        raw: "SYS427032ekh_1:$&iaau:[2001:db8::1]:2000",
        want: {
          scheme: "http",
          host: "2001:db8::1",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "myproxy:8080:alice:secret",
        want: {
          scheme: "http",
          host: "myproxy",
          port: "8080",
          username: "alice",
          password: "secret",
        },
        explicit: false,
      },
      {
        raw: "proxyus.rola.vip：2000：SYS427032ekh_1：$&iaau",
        want: {
          scheme: "http",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: false,
      },
      {
        raw: "Proxy Type: socks5\nProxy Host: proxyus.rola.vip\nProxy Port: 2000\nProxy User: SYS427032ekh_1\nProxy Pass: $&iaau",
        want: {
          scheme: "socks5",
          host: "proxyus.rola.vip",
          port: "2000",
          username: "SYS427032ekh_1",
          password: "$&iaau",
        },
        explicit: true,
      },
    ];

    for (const tc of cases) {
      const res = colabOneParseAssignProxyInput(tc.raw);
      expect(res.ok, tc.raw).toBe(true);
      if (!res.ok) continue;
      expect(res.schemeExplicit, tc.raw).toBe(tc.explicit);
      expect(res.fields, tc.raw).toEqual(tc.want);
    }
  });

  it("rejects unsupported schemes, bad ports, paths, and empty input", () => {
    expect(colabOneParseAssignProxyInput("   ")).toEqual({
      ok: false,
      errorCode: "empty",
    });
    expect(colabOneParseAssignProxyInput("ftp://127.0.0.1:21")).toEqual({
      ok: false,
      errorCode: "unsupported_scheme",
      detail: "ftp",
    });
    expect(colabOneParseAssignProxyInput("http://127.0.0.1:99999")).toEqual({
      ok: false,
      errorCode: "invalid_port",
    });
    expect(colabOneParseAssignProxyInput("127.0.0.1:99999")).toEqual({
      ok: false,
      errorCode: "invalid_port",
    });
    expect(colabOneParseAssignProxyInput("http://127.0.0.1:7890/path")).toEqual({
      ok: false,
      errorCode: "path_not_allowed",
    });
    expect(
      colabOneParseAssignProxyInput("http://user:pass@127.0.0.1:8080/foo@bar"),
    ).toEqual({
      ok: false,
      errorCode: "path_not_allowed",
    });
    expect(colabOneParseAssignProxyInput("not a proxy at all")).toEqual({
      ok: false,
      errorCode: "unrecognized",
    });
  });
});

describe("colabOneShouldAutoParseProxyPaste", () => {
  it("keeps plain hostnames and IPs as normal paste, auto-parses structured proxies", () => {
    expect(colabOneShouldAutoParseProxyPaste("proxyus.rola.vip")).toBe(false);
    expect(colabOneShouldAutoParseProxyPaste("127.0.0.1")).toBe(false);
    expect(colabOneShouldAutoParseProxyPaste("::1")).toBe(false);
    expect(colabOneShouldAutoParseProxyPaste("2001:db8::1")).toBe(false);

    expect(
      colabOneShouldAutoParseProxyPaste(
        "proxyus.rola.vip:2000:SYS427032ekh_1:$&iaau",
      ),
    ).toBe(true);
    expect(colabOneShouldAutoParseProxyPaste("127.0.0.1:7890")).toBe(true);
    expect(
      colabOneShouldAutoParseProxyPaste("socks5://user:pass@1.2.3.4:1080"),
    ).toBe(true);
    expect(
      colabOneShouldAutoParseProxyPaste("http://127.0.0.1"),
    ).toBe(true);
  });
});

describe("colabOneBuildAssignProxyUrl & colabOneHasAssignProxyDraft", () => {
  it("builds canonical RFC 3986 proxy URLs with default ports and auth encoding", () => {
    const built = colabOneBuildAssignProxyUrl({
      scheme: "socks5",
      host: "proxyus.rola.vip",
      port: "2000",
      username: "SYS427032ekh_1",
      password: "$&iaau",
    });
    expect(built).toEqual({
      ok: true,
      url: "socks5://SYS427032ekh_1:%24%26iaau@proxyus.rola.vip:2000",
      maskedUrl: "socks5://proxyus.rola.vip:2000",
      scheme: "socks5",
      host: "proxyus.rola.vip",
      port: 2000,
      hasAuth: true,
    });

    const defaultPort = colabOneBuildAssignProxyUrl({
      scheme: "socks5",
      host: "::1",
      port: "",
      username: "",
      password: "",
    });
    expect(defaultPort).toEqual({
      ok: true,
      url: "socks5://[::1]:1080",
      maskedUrl: "socks5://[::1]:1080",
      scheme: "socks5",
      host: "::1",
      port: 1080,
      hasAuth: false,
    });

    const userOnly = colabOneBuildAssignProxyUrl({
      scheme: "http",
      host: "127.0.0.1",
      port: "7890",
      username: "alice",
      password: "",
    });
    expect(userOnly.ok).toBe(true);
    if (userOnly.ok) {
      expect(userOnly.url).toBe("http://alice@127.0.0.1:7890");
    }

    const passOnly = colabOneBuildAssignProxyUrl({
      scheme: "http",
      host: "127.0.0.1",
      port: "7890",
      username: "",
      password: "p@s:w",
    });
    expect(passOnly.ok).toBe(true);
    if (passOnly.ok) {
      expect(passOnly.url).toBe("http://:p%40s%3Aw@127.0.0.1:7890");
    }
  });

  it("validates host, port, and SOCKS5 credential length", () => {
    expect(
      colabOneBuildAssignProxyUrl(createEmptyColabOneAssignProxyFields()),
    ).toEqual({ ok: false, errorCode: "invalid_host" });

    expect(
      colabOneBuildAssignProxyUrl({
        scheme: "http",
        host: "127.0.0.1",
        port: "70000",
        username: "",
        password: "",
      }),
    ).toEqual({ ok: false, errorCode: "invalid_port" });

    expect(
      colabOneBuildAssignProxyUrl({
        scheme: "socks5",
        host: "127.0.0.1",
        port: "1080",
        username: "u".repeat(256),
        password: "pw",
      }),
    ).toEqual({ ok: false, errorCode: "socks5_credentials_too_long" });

    expect(
      colabOneHasAssignProxyDraft(createEmptyColabOneAssignProxyFields(), ""),
    ).toBe(false);
    expect(
      colabOneHasAssignProxyDraft(
        { ...createEmptyColabOneAssignProxyFields(), host: "1.2.3.4" },
        "",
      ),
    ).toBe(true);
    expect(
      colabOneHasAssignProxyDraft(
        createEmptyColabOneAssignProxyFields(),
        "1.2.3.4:8080",
      ),
    ).toBe(true);
  });
});
