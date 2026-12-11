export type ColabOneAssignProxyScheme = "http" | "https" | "socks5" | "socks5h";

export interface ColabOneAssignProxyFields {
  scheme: ColabOneAssignProxyScheme;
  host: string;
  port: string;
  username: string;
  password: string;
}

export type ColabOneAssignProxyErrorCode =
  | "empty"
  | "unsupported_scheme"
  | "invalid_host"
  | "invalid_port"
  | "path_not_allowed"
  | "socks5_credentials_too_long"
  | "control_chars"
  | "unrecognized";

export type ColabOneAssignProxyParseResult =
  | {
      ok: true;
      fields: ColabOneAssignProxyFields;
      schemeExplicit: boolean;
      format:
        | "url"
        | "host_port_user_pass"
        | "user_pass_host_port"
        | "user_pass_at_host_port"
        | "host_port_at_user_pass"
        | "host_port"
        | "scheme_host_port"
        | "delimited"
        | "key_value"
        | "json"
        | "curl"
        | "env"
        | "surge"
        | "socks_base64";
    }
  | {
      ok: false;
      errorCode: ColabOneAssignProxyErrorCode;
      detail?: string;
    };

export type ColabOneAssignProxyBuildResult =
  | {
      ok: true;
      url: string;
      maskedUrl: string;
      scheme: ColabOneAssignProxyScheme;
      host: string;
      port: number;
      hasAuth: boolean;
    }
  | {
      ok: false;
      errorCode: ColabOneAssignProxyErrorCode;
      detail?: string;
    };

export const COLABONE_ASSIGN_PROXY_SCHEMES: readonly {
  value: ColabOneAssignProxyScheme;
  label: string;
  defaultPort: number;
}[] = [
  { value: "http", label: "HTTP", defaultPort: 80 },
  { value: "https", label: "HTTPS", defaultPort: 443 },
  { value: "socks5", label: "SOCKS5", defaultPort: 1080 },
  { value: "socks5h", label: "SOCKS5h", defaultPort: 1080 },
];

export const COLABONE_ASSIGN_PROXY_DEFAULT_PORTS: Record<
  ColabOneAssignProxyScheme,
  number
> = {
  http: 80,
  https: 443,
  socks5: 1080,
  socks5h: 1080,
};

export function createEmptyColabOneAssignProxyFields(
  scheme: ColabOneAssignProxyScheme = "http",
): ColabOneAssignProxyFields {
  return {
    scheme,
    host: "",
    port: "",
    username: "",
    password: "",
  };
}

const DOMAIN_ASCII_LABEL_RE =
  /^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/;

const SCHEME_ALIAS_MAP: Record<string, ColabOneAssignProxyScheme> = {
  http: "http",
  "http-proxy": "http",
  https: "https",
  "https-proxy": "https",
  socks: "socks5",
  socks5: "socks5",
  socks5a: "socks5",
  "socks5-proxy": "socks5",
  socks5h: "socks5h",
  "socks5-remote": "socks5h",
};

function normalizeSchemeToken(raw: string): ColabOneAssignProxyScheme | null {
  const key = raw.trim().toLowerCase();
  return SCHEME_ALIAS_MAP[key] ?? null;
}

function stripOuterWrapper(raw: string): string {
  let text = raw
    .replace(/[\uFEFF\u200B-\u200D\u2060]/g, "")
    .trim();
  for (let i = 0; i < 3; i += 1) {
    if (
      (text.startsWith('"') && text.endsWith('"') && text.length >= 2) ||
      (text.startsWith("'") && text.endsWith("'") && text.length >= 2) ||
      (text.startsWith("`") && text.endsWith("`") && text.length >= 2) ||
      (text.startsWith("<") && text.endsWith(">") && text.length >= 2)
    ) {
      text = text.slice(1, -1).trim();
    } else {
      break;
    }
  }
  return text;
}

function hasControlOrSpaceChars(text: string): boolean {
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code <= 32 || code === 127) {
      return true;
    }
  }
  return /\s/.test(text);
}

function hasControlCharsOnly(text: string): boolean {
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code < 32 || code === 127) {
      return true;
    }
  }
  return false;
}

function isStrictIPv4(host: string): boolean {
  const parts = host.split(".");
  if (parts.length !== 4) return false;
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return false;
    if (part.length > 1 && part.startsWith("0")) return false;
    const n = Number(part);
    if (n < 0 || n > 255) return false;
  }
  return true;
}

function isStrictIPv6(rawHost: string): boolean {
  let host = rawHost;
  if (host.startsWith("[") && host.endsWith("]")) {
    host = host.slice(1, -1);
  }
  if (!host || !host.includes(":") || host.includes("%")) return false;
  if (/[^0-9a-fA-F:.]/.test(host)) return false;

  const doubleColonParts = host.split("::");
  if (doubleColonParts.length > 2) return false;

  const parseGroups = (segment: string): number => {
    if (!segment) return 0;
    const groups = segment.split(":");
    let count = 0;
    for (let i = 0; i < groups.length; i += 1) {
      const g = groups[i];
      if (!g) return -1;
      if (g.includes(".")) {
        if (i !== groups.length - 1 || !isStrictIPv4(g)) return -1;
        count += 2;
      } else if (/^[0-9a-fA-F]{1,4}$/.test(g)) {
        count += 1;
      } else {
        return -1;
      }
    }
    return count;
  };

  if (doubleColonParts.length === 1) {
    return parseGroups(doubleColonParts[0]) === 8;
  }
  const left = parseGroups(doubleColonParts[0]);
  const right = parseGroups(doubleColonParts[1]);
  if (left < 0 || right < 0) return false;
  return left + right < 8;
}

function stripBrackets(host: string): string {
  const trimmed = host.trim();
  if (trimmed.startsWith("[") && trimmed.endsWith("]")) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

function isValidProxyHost(rawHost: string): boolean {
  const clean = stripBrackets(rawHost);
  if (!clean || clean.includes("%") || hasControlOrSpaceChars(clean)) {
    return false;
  }
  if (isStrictIPv4(clean)) return true;
  if (isStrictIPv6(clean)) return true;
  if (clean.includes(":") || clean.includes("[") || clean.includes("]")) {
    return false;
  }
  const trimmed = clean.replace(/\.+$/, "");
  if (!trimmed || trimmed.length > 253) return false;
  const labels = trimmed.split(/[.。\uFF0E\uFF61]/);
  for (const label of labels) {
    if (!label || label.length > 63) return false;
    const isAscii = /^[\x00-\x7F]+$/.test(label);
    if (isAscii) {
      if (!DOMAIN_ASCII_LABEL_RE.test(label)) return false;
    } else {
      if (/[/?#@:\\[\]"'<>|;,=*+!$`~^(){}]/.test(label)) return false;
      if (label.toLowerCase().startsWith("xn--")) return false;
    }
  }
  return true;
}

function looksLikeProxyHost(rawHost: string): boolean {
  const clean = stripBrackets(rawHost);
  if (!isValidProxyHost(clean)) return false;
  if (isStrictIPv4(clean) || isStrictIPv6(clean)) return true;
  if (clean.toLowerCase() === "localhost") return true;
  if (!clean.includes(".") && !/[。\uFF0E\uFF61]/.test(clean)) return false;
  if (/^\d+(?:\.\d+)*$/.test(clean)) return false;
  return true;
}

function parseStrictPort(rawPort: string): number | null {
  const clean = rawPort.trim();
  if (!/^\d+$/.test(clean)) return null;
  const num = Number(clean);
  if (!Number.isSafeInteger(num) || num < 1 || num > 65535) return null;
  return num;
}

function rfc3986Encode(value: string): string {
  const bytes = new TextEncoder().encode(value);
  const hex = "0123456789ABCDEF";
  let out = "";
  for (let i = 0; i < bytes.length; i += 1) {
    const b = bytes[i];
    const unreserved =
      (b >= 0x41 && b <= 0x5a) ||
      (b >= 0x61 && b <= 0x7a) ||
      (b >= 0x30 && b <= 0x39) ||
      b === 0x2d ||
      b === 0x2e ||
      b === 0x5f ||
      b === 0x7e;
    if (unreserved) {
      out += String.fromCharCode(b);
    } else {
      out += "%" + hex[b >> 4] + hex[b & 0x0f];
    }
  }
  return out;
}

function percentUnquote(value: string): string {
  if (!value.includes("%")) return value;
  const bytes: number[] = [];
  const encoder = new TextEncoder();
  for (let i = 0; i < value.length; ) {
    if (
      value[i] === "%" &&
      i + 2 < value.length &&
      /^[0-9a-fA-F]{2}$/.test(value.slice(i + 1, i + 3))
    ) {
      bytes.push(parseInt(value.slice(i + 1, i + 3), 16));
      i += 3;
      continue;
    }
    const cp = value.codePointAt(i)!;
    const ch = String.fromCodePoint(cp);
    const encoded = encoder.encode(ch);
    for (let j = 0; j < encoded.length; j += 1) {
      bytes.push(encoded[j]);
    }
    i += ch.length;
  }
  try {
    return new TextDecoder("utf-8", { fatal: false }).decode(
      new Uint8Array(bytes),
    );
  } catch {
    return value;
  }
}

function utf8ByteLength(value: string): number {
  return new TextEncoder().encode(value).length;
}

function formatHostForUrl(host: string): string {
  const clean = stripBrackets(host);
  if (clean.includes(":")) {
    return `[${clean}]`;
  }
  return clean;
}

function splitHostPortToken(
  token: string,
  requireExplicitPort: boolean,
): { host: string; port: string } | null {
  const text = token.trim();
  if (!text) return null;

  if (text.startsWith("[")) {
    const closeIdx = text.indexOf("]");
    if (closeIdx < 0) return null;
    const rawHost = text.slice(1, closeIdx);
    if (!isStrictIPv6(rawHost)) return null;
    const after = text.slice(closeIdx + 1);
    if (!after) {
      if (requireExplicitPort) return null;
      return { host: rawHost, port: "" };
    }
    if (!after.startsWith(":")) return null;
    const rawPort = after.slice(1);
    if (!rawPort) {
      if (requireExplicitPort) return null;
      return { host: rawHost, port: "" };
    }
    const port = parseStrictPort(rawPort);
    if (port === null) return null;
    return { host: rawHost, port: String(port) };
  }

  if (text.includes("[") || text.includes("]")) return null;

  const firstColon = text.indexOf(":");
  if (firstColon < 0) {
    if (requireExplicitPort) return null;
    if (!isValidProxyHost(text)) return null;
    return { host: text, port: "" };
  }
  // Multiple colons without brackets cannot be host:port (unless bare IPv6, which has no port).
  if (text.indexOf(":", firstColon + 1) >= 0) return null;

  const rawHost = text.slice(0, firstColon);
  const rawPort = text.slice(firstColon + 1);
  if (!isValidProxyHost(rawHost)) return null;
  if (!rawPort) {
    if (requireExplicitPort) return null;
    return { host: rawHost, port: "" };
  }
  const port = parseStrictPort(rawPort);
  if (port === null) return null;
  return { host: rawHost, port: String(port) };
}

function splitColonHostPortPrefix(
  text: string,
): { host: string; port: string; rest: string } | null {
  if (!text) return null;
  if (text.startsWith("[")) {
    const closeIdx = text.indexOf("]");
    if (closeIdx < 0) return null;
    const rawHost = text.slice(1, closeIdx);
    if (!isStrictIPv6(rawHost)) return null;
    if (text[closeIdx + 1] !== ":") return null;
    const afterHost = text.slice(closeIdx + 2);
    const nextColon = afterHost.indexOf(":");
    if (nextColon < 0) return null;
    const rawPort = afterHost.slice(0, nextColon);
    const port = parseStrictPort(rawPort);
    if (port === null) return null;
    return {
      host: rawHost,
      port: String(port),
      rest: afterHost.slice(nextColon + 1),
    };
  }

  const firstColon = text.indexOf(":");
  if (firstColon <= 0) return null;
  const rawHost = text.slice(0, firstColon);
  if (!isValidProxyHost(rawHost)) return null;
  const afterHost = text.slice(firstColon + 1);
  const secondColon = afterHost.indexOf(":");
  if (secondColon <= 0) return null;
  const rawPort = afterHost.slice(0, secondColon);
  const port = parseStrictPort(rawPort);
  if (port === null) return null;
  return {
    host: rawHost,
    port: String(port),
    rest: afterHost.slice(secondColon + 1),
  };
}

function splitUserPassPair(
  raw: string,
  decodePercent: boolean,
): { username: string; password: string } {
  const colonIdx = raw.indexOf(":");
  if (colonIdx < 0) {
    return {
      username: decodePercent ? percentUnquote(raw) : raw,
      password: "",
    };
  }
  const rawUser = raw.slice(0, colonIdx);
  const rawPass = raw.slice(colonIdx + 1);
  return {
    username: decodePercent ? percentUnquote(rawUser) : rawUser,
    password: decodePercent ? percentUnquote(rawPass) : rawPass,
  };
}

function tryDecodeBase64Utf8(raw: string): string | null {
  const clean = raw.trim().replace(/-/g, "+").replace(/_/g, "/");
  if (!clean || clean.length < 4 || /[^A-Za-z0-9+/=]/.test(clean)) return null;
  const padded =
    clean.length % 4 === 0
      ? clean
      : clean + "=".repeat(4 - (clean.length % 4));
  try {
    const binary = atob(padded);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    const decoded = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    if (!decoded || hasControlCharsOnly(decoded)) return null;
    return decoded;
  } catch {
    return null;
  }
}

function parseSchemeUrl(
  text: string,
): ColabOneAssignProxyParseResult | null {
  const schemeIdx = text.indexOf("://");
  if (schemeIdx <= 0) return null;

  const rawScheme = text.slice(0, schemeIdx).trim();
  if (!/^[a-zA-Z][a-zA-Z0-9+.-]*$/.test(rawScheme)) return null;

  const scheme = normalizeSchemeToken(rawScheme);
  if (!scheme) {
    return {
      ok: false,
      errorCode: "unsupported_scheme",
      detail: rawScheme,
    };
  }

  let rest = text.slice(schemeIdx + 3);
  if (!rest) {
    return { ok: false, errorCode: "invalid_host" };
  }

  // Handle Shadowrocket / v2rayN `socks://base64(user:pass@host:port)#tag`
  if (rawScheme.toLowerCase() === "socks" || rawScheme.toLowerCase() === "socks5") {
    const hashIdx = rest.indexOf("#");
    const withoutFrag = hashIdx >= 0 ? rest.slice(0, hashIdx) : rest;
    if (
      !withoutFrag.includes("@") &&
      !withoutFrag.includes(":") &&
      !withoutFrag.includes(".")
    ) {
      const decoded = tryDecodeBase64Utf8(withoutFrag);
      if (decoded) {
        const inner = colabOneParseAssignProxyInput(decoded, scheme);
        if (inner.ok) {
          return {
            ok: true,
            fields: {
              ...inner.fields,
              scheme,
            },
            schemeExplicit: true,
            format: "socks_base64",
          };
        }
      }
    }
  }

  // 1) Reject explicit path/query/fragment after a complete authority that already has '@'
  //    (e.g. `http://user:pass@127.0.0.1:8080/foo@bar` must be rejected, while
  //    `socks5h://user:p@ss#1?2@proxy.example.com:1080` has raw '@'/'#'/'?' in the password).
  const firstTailIdx = rest.search(/[/?#]/);
  const stdAuthority = firstTailIdx >= 0 ? rest.slice(0, firstTailIdx) : rest;
  const stdTail = firstTailIdx >= 0 ? rest.slice(firstTailIdx) : "";
  const isForbiddenTail =
    Boolean(stdTail) &&
    stdTail !== "/" &&
    stdTail !== "/?#" &&
    stdTail !== "/?" &&
    stdTail !== "/#";
  if (stdAuthority.includes("@") && isForbiddenTail) {
    const stdHostPart = stdAuthority.slice(stdAuthority.lastIndexOf("@") + 1);
    const stdHasRealHost =
      splitHostPortToken(stdHostPart, true) !== null ||
      looksLikeProxyHost(stdHostPart);
    const lastAtInRest = rest.lastIndexOf("@");
    const tailAfterLastAt = rest
      .slice(lastAtInRest + 1)
      .replace(/\/(?:\?#?)?$/, "");
    const tailHasExplicitHostPort =
      splitHostPortToken(tailAfterLastAt, true) !== null;
    if (stdHasRealHost && !tailHasExplicitHostPort) {
      return { ok: false, errorCode: "path_not_allowed" };
    }
  }

  // 2) Support scheme://user:pass@host[:port] even when raw password contains #, ?, /, or @
  const lastAt = rest.lastIndexOf("@");
  if (lastAt >= 0) {
    const beforeAt = rest.slice(0, lastAt);
    const afterAtRaw = rest.slice(lastAt + 1);
    const afterAtNoSlash = afterAtRaw.replace(/\/(?:\?#?)?$/, "");
    const hpExplicitPort = splitHostPortToken(afterAtNoSlash, true);
    const hpNoPort = hpExplicitPort
      ? null
      : splitHostPortToken(afterAtNoSlash, false);
    // Avoid misparsing `scheme://host:port:user:p@ss` where `afterAtNoSlash` is a password tail:
    // accept portless `afterAtNoSlash` only when it looks like a real host OR `beforeAt` is not `host:port:...`.
    const beforeStartsWithHostPort = Boolean(
      splitColonHostPortPrefix(beforeAt),
    );
    const hp =
      hpExplicitPort ??
      (hpNoPort &&
      (looksLikeProxyHost(hpNoPort.host) || !beforeStartsWithHostPort)
        ? hpNoPort
        : null);

    if (hp) {
      let userinfo = beforeAt;
      // Shadowrocket `socks://base64(user:pass)@host:port` (restricted to `socks://` so
      // standard RFC 3986 `socks5://username@host:port` is never misdecoded as base64).
      if (
        rawScheme.toLowerCase() === "socks" &&
        userinfo &&
        !userinfo.includes(":")
      ) {
        const decoded = tryDecodeBase64Utf8(userinfo);
        if (decoded && decoded.includes(":")) {
          const { username, password } = splitUserPassPair(decoded, false);
          return {
            ok: true,
            fields: {
              scheme,
              host: hp.host,
              port: hp.port,
              username,
              password,
            },
            schemeExplicit: true,
            format: "socks_base64",
          };
        }
      }
      const { username, password } =
        userinfo === "" || userinfo === ":"
          ? { username: "", password: "" }
          : splitUserPassPair(userinfo, true);
      return {
        ok: true,
        fields: {
          scheme,
          host: hp.host,
          port: hp.port,
          username,
          password,
        },
        schemeExplicit: true,
        format: "url",
      };
    }

    // 2b) Support scheme://host:port@user:pass
    const firstAt = rest.indexOf("@");
    const leftHP = splitHostPortToken(rest.slice(0, firstAt), true);
    if (leftHP) {
      const rightUserPass = rest.slice(firstAt + 1);
      const { username, password } = splitUserPassPair(rightUserPass, false);
      return {
        ok: true,
        fields: {
          scheme,
          host: leftHP.host,
          port: leftHP.port,
          username,
          password,
        },
        schemeExplicit: true,
        format: "host_port_at_user_pass",
      };
    }
  }

  // 2c) Support scheme://host:port:user[:pass] (also works when password contains '@', e.g. `p@ss`)
  {
    const withoutSlash = rest.endsWith("/") ? rest.slice(0, -1) : rest;
    const colonPrefix = splitColonHostPortPrefix(withoutSlash);
    if (colonPrefix && colonPrefix.rest !== "") {
      const { username, password } = splitUserPassPair(colonPrefix.rest, false);
      return {
        ok: true,
        fields: {
          scheme,
          host: colonPrefix.host,
          port: colonPrefix.port,
          username,
          password,
        },
        schemeExplicit: true,
        format: "host_port_user_pass",
      };
    }
  }

  // 3) Standard scheme://host[:port][tail] validation (catches invalid ports/paths deterministically)
  const tailIdx = rest.search(/[/?#]/);
  const authority = tailIdx >= 0 ? rest.slice(0, tailIdx) : rest;
  const tail = tailIdx >= 0 ? rest.slice(tailIdx) : "";
  if (tail && tail !== "/" && tail !== "/?#" && tail !== "/?" && tail !== "/#") {
    return { ok: false, errorCode: "path_not_allowed" };
  }

  let hostport = authority;
  let username = "";
  let password = "";
  const authAt = authority.lastIndexOf("@");
  if (authAt >= 0) {
    const userinfo = authority.slice(0, authAt);
    hostport = authority.slice(authAt + 1);
    if (userinfo !== "" && userinfo !== ":") {
      const pair = splitUserPassPair(userinfo, true);
      username = pair.username;
      password = pair.password;
    }
  }

  // Check port error vs host error cleanly
  if (hostport.startsWith("[")) {
    const closeIdx = hostport.indexOf("]");
    if (closeIdx < 0) return { ok: false, errorCode: "invalid_host" };
    const rawHost = hostport.slice(1, closeIdx);
    if (!isStrictIPv6(rawHost)) return { ok: false, errorCode: "invalid_host" };
    const after = hostport.slice(closeIdx + 1);
    if (after) {
      if (!after.startsWith(":")) return { ok: false, errorCode: "invalid_host" };
      const rawPort = after.slice(1);
      if (rawPort) {
        const port = parseStrictPort(rawPort);
        if (port === null) return { ok: false, errorCode: "invalid_port" };
        return {
          ok: true,
          fields: {
            scheme,
            host: rawHost,
            port: String(port),
            username,
            password,
          },
          schemeExplicit: true,
          format: "url",
        };
      }
    }
    return {
      ok: true,
      fields: { scheme, host: rawHost, port: "", username, password },
      schemeExplicit: true,
      format: "url",
    };
  }

  if (hostport.includes("[") || hostport.includes("]")) {
    return { ok: false, errorCode: "invalid_host" };
  }
  const colonIdx = hostport.indexOf(":");
  if (colonIdx >= 0) {
    const rawHost = hostport.slice(0, colonIdx);
    const rawPort = hostport.slice(colonIdx + 1);
    if (!isValidProxyHost(rawHost)) {
      return { ok: false, errorCode: "invalid_host" };
    }
    if (rawPort) {
      const port = parseStrictPort(rawPort);
      if (port === null) {
        return { ok: false, errorCode: "invalid_port" };
      }
      return {
        ok: true,
        fields: {
          scheme,
          host: rawHost,
          port: String(port),
          username,
          password,
        },
        schemeExplicit: true,
        format: "url",
      };
    }
    return {
      ok: true,
      fields: { scheme, host: rawHost, port: "", username, password },
      schemeExplicit: true,
      format: "url",
    };
  }

  if (!isValidProxyHost(hostport)) {
    return { ok: false, errorCode: "invalid_host" };
  }
  return {
    ok: true,
    fields: { scheme, host: hostport, port: "", username, password },
    schemeExplicit: true,
    format: "url",
  };
}

function parseSingleTokenNoScheme(
  text: string,
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  if (!text || /\s/.test(text)) return null;

  // 1) user[:pass]@host:port (right of LAST '@' is valid host with explicit port)
  const lastAt = text.lastIndexOf("@");
  if (lastAt >= 0) {
    const rightHP = splitHostPortToken(text.slice(lastAt + 1), true);
    if (rightHP) {
      const userinfo = text.slice(0, lastAt);
      const { username, password } =
        userinfo === "" || userinfo === ":"
          ? { username: "", password: "" }
          : splitUserPassPair(userinfo, false);
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: rightHP.host,
          port: rightHP.port,
          username,
          password,
        },
        schemeExplicit: false,
        format: "user_pass_at_host_port",
      };
    }

    // 2) host:port@user[:pass] (left of FIRST '@' is valid host with explicit port)
    const firstAt = text.indexOf("@");
    const leftHP = splitHostPortToken(text.slice(0, firstAt), true);
    if (leftHP) {
      const rightUserPass = text.slice(firstAt + 1);
      const { username, password } = splitUserPassPair(rightUserPass, false);
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: leftHP.host,
          port: leftHP.port,
          username,
          password,
        },
        schemeExplicit: false,
        format: "host_port_at_user_pass",
      };
    }
  }

  // 3) host:port:user[:pass] when host clearly looks like an IP, localhost, or domain
  //    (also supports [ipv6]:port:user[:pass] and raw '@', ':', '$', '&' in password)
  const colonPrefix = splitColonHostPortPrefix(text);
  if (
    colonPrefix &&
    colonPrefix.rest !== "" &&
    looksLikeProxyHost(colonPrefix.host)
  ) {
    const { username, password } = splitUserPassPair(colonPrefix.rest, false);
    return {
      ok: true,
      fields: {
        scheme: fallbackScheme,
        host: colonPrefix.host,
        port: colonPrefix.port,
        username,
        password,
      },
      schemeExplicit: false,
      format: "host_port_user_pass",
    };
  }

  // 4) scheme:host:port[:user[:pass]]
  const firstColon = text.indexOf(":");
  if (firstColon > 0) {
    const maybeScheme = normalizeSchemeToken(text.slice(0, firstColon));
    if (maybeScheme) {
      const remainder = text.slice(firstColon + 1);
      const prefixedColon = splitColonHostPortPrefix(remainder);
      if (prefixedColon) {
        const { username, password } = splitUserPassPair(
          prefixedColon.rest,
          false,
        );
        return {
          ok: true,
          fields: {
            scheme: maybeScheme,
            host: prefixedColon.host,
            port: prefixedColon.port,
            username,
            password,
          },
          schemeExplicit: true,
          format: "scheme_host_port",
        };
      }
      const prefixedHP = splitHostPortToken(remainder, true);
      if (prefixedHP) {
        return {
          ok: true,
          fields: {
            scheme: maybeScheme,
            host: prefixedHP.host,
            port: prefixedHP.port,
            username: "",
            password: "",
          },
          schemeExplicit: true,
          format: "scheme_host_port",
        };
      }
    }
  }

  // 5) user:pass:host:port (supports IPv4, domain, localhost, [IPv6], and colons in password)
  const trailingHostPortMatch = text.match(/^(.+?):(\[[^\]]+\]|[^:]+):(\d+)$/);
  if (trailingHostPortMatch) {
    const [, userPassPart, rawHost, rawPort] = trailingHostPortMatch;
    const port = parseStrictPort(rawPort);
    if (
      port !== null &&
      looksLikeProxyHost(rawHost) &&
      userPassPart.includes(":")
    ) {
      const { username, password } = splitUserPassPair(userPassPart, false);
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: stripBrackets(rawHost),
          port: String(port),
          username,
          password,
        },
        schemeExplicit: false,
        format: "user_pass_host_port",
      };
    }
  }

  // 5b) Single-label non-numeric host:port:user[:pass] fallback (e.g. `myproxy:8080:alice:secret`)
  if (
    colonPrefix &&
    colonPrefix.rest !== "" &&
    !/^\d+$/.test(colonPrefix.host)
  ) {
    const { username, password } = splitUserPassPair(colonPrefix.rest, false);
    return {
      ok: true,
      fields: {
        scheme: fallbackScheme,
        host: colonPrefix.host,
        port: colonPrefix.port,
        username,
        password,
      },
      schemeExplicit: false,
      format: "host_port_user_pass",
    };
  }

  // 6) user[:pass]@host (no port, right side looks like host)
  if (lastAt >= 0) {
    const rightHost = text.slice(lastAt + 1);
    if (looksLikeProxyHost(rightHost)) {
      const userinfo = text.slice(0, lastAt);
      const { username, password } = splitUserPassPair(userinfo, false);
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: stripBrackets(rightHost),
          port: "",
          username,
          password,
        },
        schemeExplicit: false,
        format: "user_pass_at_host_port",
      };
    }
  }

  // 7) host:port
  const hp = splitHostPortToken(text, true);
  if (hp) {
    return {
      ok: true,
      fields: {
        scheme: fallbackScheme,
        host: hp.host,
        port: hp.port,
        username: "",
        password: "",
      },
      schemeExplicit: false,
      format: "host_port",
    };
  }

  // 8) Detect host:invalid_port cleanly for better error feedback
  const singleColon = text.indexOf(":");
  if (
    singleColon > 0 &&
    text.indexOf(":", singleColon + 1) < 0 &&
    !text.includes("@")
  ) {
    const maybeHost = text.slice(0, singleColon);
    const maybePort = text.slice(singleColon + 1);
    if (looksLikeProxyHost(maybeHost) && maybePort && parseStrictPort(maybePort) === null) {
      return { ok: false, errorCode: "invalid_port" };
    }
  }

  return null;
}

function tokenizeShellArgs(input: string): string[] {
  const tokens: string[] = [];
  let current = "";
  let quote: "'" | '"' | null = null;
  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i];
    if (quote) {
      if (ch === quote) {
        quote = null;
      } else if (ch === "\\" && quote === '"' && i + 1 < input.length) {
        i += 1;
        current += input[i];
      } else {
        current += ch;
      }
      continue;
    }
    if (ch === "'" || ch === '"') {
      quote = ch;
    } else if (/\s/.test(ch)) {
      if (current) {
        tokens.push(current);
        current = "";
      }
    } else {
      current += ch;
    }
  }
  if (current) tokens.push(current);
  return tokens;
}

function parseCurlCommand(
  text: string,
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  if (!/^curl(?:\s|$)/i.test(text)) return null;
  const tokens = tokenizeShellArgs(text);
  let proxyArg = "";
  let proxyUserArg = "";
  let forcedScheme: ColabOneAssignProxyScheme | null = null;

  for (let i = 1; i < tokens.length; i += 1) {
    const tok = tokens[i];
    if (tok === "-x" || tok === "--proxy") {
      proxyArg = tokens[i + 1] ?? "";
      i += 1;
    } else if (tok.startsWith("--proxy=")) {
      proxyArg = tok.slice("--proxy=".length);
    } else if (tok.startsWith("-x") && tok.length > 2) {
      proxyArg = tok.slice(2);
    } else if (tok === "--socks5") {
      forcedScheme = "socks5";
      proxyArg = tokens[i + 1] ?? "";
      i += 1;
    } else if (tok.startsWith("--socks5=")) {
      forcedScheme = "socks5";
      proxyArg = tok.slice("--socks5=".length);
    } else if (tok === "--socks5-hostname") {
      forcedScheme = "socks5h";
      proxyArg = tokens[i + 1] ?? "";
      i += 1;
    } else if (tok.startsWith("--socks5-hostname=")) {
      forcedScheme = "socks5h";
      proxyArg = tok.slice("--socks5-hostname=".length);
    } else if (tok === "-U" || tok === "--proxy-user") {
      proxyUserArg = tokens[i + 1] ?? "";
      i += 1;
    } else if (tok.startsWith("--proxy-user=")) {
      proxyUserArg = tok.slice("--proxy-user=".length);
    }
  }

  if (!proxyArg) return null;
  const parsed = colabOneParseAssignProxyInput(
    proxyArg,
    forcedScheme ?? fallbackScheme,
  );
  if (!parsed.ok) return parsed;

  const fields = { ...parsed.fields };
  if (forcedScheme && !parsed.schemeExplicit) {
    fields.scheme = forcedScheme;
  }
  if (proxyUserArg && !fields.username && !fields.password) {
    const pair = splitUserPassPair(proxyUserArg, false);
    fields.username = pair.username;
    fields.password = pair.password;
  }
  return {
    ok: true,
    fields,
    schemeExplicit: parsed.schemeExplicit || forcedScheme !== null,
    format: "curl",
  };
}

function parseEnvAssignment(
  text: string,
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  const match = text.match(
    /^(?:export\s+|set\s+|\$env:)?(https?_proxy|all_proxy|socks5?_proxy)\s*=\s*(.+)$/i,
  );
  if (!match) return null;
  const varName = match[1].toLowerCase();
  const rawVal = stripOuterWrapper(match[2]);
  if (!rawVal) return null;

  const impliedScheme: ColabOneAssignProxyScheme | null =
    varName.startsWith("socks") ? "socks5" : null;
  const parsed = colabOneParseAssignProxyInput(
    rawVal,
    impliedScheme ?? fallbackScheme,
  );
  if (!parsed.ok) return parsed;
  return {
    ok: true,
    fields: parsed.fields,
    schemeExplicit: parsed.schemeExplicit || impliedScheme !== null,
    format: "env",
  };
}

function normalizeKvKey(raw: string): string {
  return stripOuterWrapper(raw)
    .toLowerCase()
    .replace(/[\s_-]+/g, "");
}

function extractFieldsFromObject(
  obj: Record<string, unknown>,
  fallbackScheme: ColabOneAssignProxyScheme,
  format: "json" | "key_value",
): ColabOneAssignProxyParseResult | null {
  const lowered: Record<string, string> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (v === null || v === undefined) continue;
    const key = normalizeKvKey(k);
    const val = typeof v === "string" || typeof v === "number" ? String(v).trim() : "";
    if (key && val) lowered[key] = stripOuterWrapper(val);
  }

  const directUrl =
    lowered["url"] ||
    lowered["proxyurl"] ||
    lowered["assignproxy"] ||
    lowered["proxy"];
  if (
    directUrl &&
    (directUrl.includes("://") ||
      directUrl.includes("@") ||
      directUrl.includes(":"))
  ) {
    const parsed = colabOneParseAssignProxyInput(directUrl, fallbackScheme);
    if (parsed.ok) {
      return {
        ...parsed,
        format,
      };
    }
  }

  const rawScheme =
    lowered["scheme"] ||
    lowered["protocol"] ||
    lowered["type"] ||
    lowered["proto"] ||
    lowered["proxytype"] ||
    lowered["协议"] ||
    lowered["协议类型"] ||
    lowered["代理协议"] ||
    lowered["类型"] ||
    "";

  const rawHost =
    lowered["host"] ||
    lowered["hostname"] ||
    lowered["server"] ||
    lowered["ip"] ||
    lowered["addr"] ||
    lowered["address"] ||
    lowered["proxyhost"] ||
    lowered["主机"] ||
    lowered["地址"] ||
    lowered["服务器"] ||
    lowered["代理主机"] ||
    lowered["代理地址"] ||
    lowered["代理ip"] ||
    lowered["主机地址"] ||
    lowered["ip地址"] ||
    lowered["服务器地址"] ||
    "";

  const rawPort =
    lowered["port"] ||
    lowered["proxyport"] ||
    lowered["端口"] ||
    lowered["端口号"] ||
    lowered["代理端口"] ||
    "";

  const username =
    lowered["username"] ||
    lowered["user"] ||
    lowered["account"] ||
    lowered["login"] ||
    lowered["proxyuser"] ||
    lowered["用户名"] ||
    lowered["账号"] ||
    lowered["代理账号"] ||
    lowered["认证账号"] ||
    lowered["用户"] ||
    "";

  const password =
    lowered["password"] ||
    lowered["pass"] ||
    lowered["pwd"] ||
    lowered["secret"] ||
    lowered["proxypass"] ||
    lowered["密码"] ||
    lowered["代理密码"] ||
    lowered["认证密码"] ||
    "";

  if (!rawHost) return null;

  let scheme: ColabOneAssignProxyScheme = fallbackScheme;
  let schemeExplicit = false;
  if (rawScheme) {
    const normalized = normalizeSchemeToken(rawScheme);
    if (!normalized) {
      return {
        ok: false,
        errorCode: "unsupported_scheme",
        detail: rawScheme,
      };
    }
    scheme = normalized;
    schemeExplicit = true;
  }

  // Handle host field that itself contains host:port
  let host = rawHost;
  let port = rawPort;
  if (!port) {
    const hp = splitHostPortToken(rawHost, true);
    if (hp) {
      host = hp.host;
      port = hp.port;
    }
  }

  host = stripBrackets(host);
  if (!isValidProxyHost(host)) {
    return { ok: false, errorCode: "invalid_host" };
  }
  if (port) {
    const parsedPort = parseStrictPort(port);
    if (parsedPort === null) {
      return { ok: false, errorCode: "invalid_port" };
    }
    port = String(parsedPort);
  }

  return {
    ok: true,
    fields: {
      scheme,
      host,
      port,
      username,
      password,
    },
    schemeExplicit,
    format,
  };
}

function parseJsonOrInlineYamlObject(
  text: string,
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  if (!text.startsWith("{") || !text.endsWith("}")) return null;
  try {
    const parsed = JSON.parse(text);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return extractFieldsFromObject(
        parsed as Record<string, unknown>,
        fallbackScheme,
        "json",
      );
    }
  } catch {
    // Try lenient Clash inline object: `{type: socks5, server: 1.2.3.4, port: 1080, username: u, password: p}`
    const inner = text.slice(1, -1).trim();
    if (!inner) return null;
    const obj: Record<string, string> = {};
    for (const part of inner.split(",")) {
      const m = part.trim().match(/^([^:=]+?)\s*[:=]\s*(.+)$/);
      if (m) {
        obj[stripOuterWrapper(m[1])] = stripOuterWrapper(m[2]);
      }
    }
    if (Object.keys(obj).length >= 2) {
      return extractFieldsFromObject(obj, fallbackScheme, "key_value");
    }
  }
  return null;
}

const KNOWN_KV_KEYS = new Set([
  "scheme",
  "protocol",
  "type",
  "proto",
  "proxytype",
  "host",
  "hostname",
  "server",
  "ip",
  "addr",
  "address",
  "proxyhost",
  "port",
  "proxyport",
  "username",
  "user",
  "account",
  "login",
  "proxyuser",
  "password",
  "pass",
  "pwd",
  "secret",
  "proxypass",
  "url",
  "proxy",
  "proxyurl",
  "assignproxy",
  "协议",
  "协议类型",
  "代理协议",
  "类型",
  "主机",
  "地址",
  "服务器",
  "代理主机",
  "代理地址",
  "代理ip",
  "主机地址",
  "ip地址",
  "服务器地址",
  "端口",
  "端口号",
  "代理端口",
  "用户名",
  "账号",
  "代理账号",
  "认证账号",
  "用户",
  "密码",
  "代理密码",
  "认证密码",
]);

function parseKeyValueBlock(
  text: string,
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  const obj: Record<string, string> = {};
  let matchedCount = 0;

  if (text.includes("\n")) {
    const lines = text
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    for (const rawLine of lines) {
      const line = rawLine.replace(/^[-*]\s+/, "");
      const m = line.match(/^([^:=：]+?)\s*[:=：]\s*(.+)$/);
      if (!m) continue;
      const key = normalizeKvKey(m[1]);
      if (KNOWN_KV_KEYS.has(key)) {
        obj[key] = stripOuterWrapper(m[2]);
        matchedCount += 1;
      }
    }
    if (matchedCount >= 1) {
      const extracted = extractFieldsFromObject(obj, fallbackScheme, "key_value");
      if (extracted) return extracted;
    }
    return null;
  }

  // Single-line key=value or key: value / key：value pairs
  if (text.includes("=") || text.includes("：") || /\s/.test(text)) {
    const normalized = text.replace(/\s*([:=：])\s*/g, "$1");
    const tokens = tokenizeShellArgs(normalized.replace(/[;,]/g, " "));
    for (const tok of tokens) {
      const m = tok.match(/^([^:=：]+)([:=：])(.+)$/);
      if (!m) continue;
      const key = normalizeKvKey(m[1]);
      const val = stripOuterWrapper(m[3]);
      if (KNOWN_KV_KEYS.has(key) && val) {
        obj[key] = val;
        matchedCount += 1;
      }
    }
    if (matchedCount >= 2) {
      const extracted = extractFieldsFromObject(obj, fallbackScheme, "key_value");
      if (extracted) return extracted;
    }
  }

  return null;
}

function parseSurgeLine(
  text: string,
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  if (!text.includes(",")) return null;
  let body = text;
  const eqIdx = body.indexOf("=");
  if (eqIdx > 0 && eqIdx < body.indexOf(",")) {
    body = body.slice(eqIdx + 1).trim();
  }
  const rawParts = body.split(",").map((p) => p.trim());
  if (rawParts.length < 3) return null;

  const scheme = normalizeSchemeToken(rawParts[0]);
  if (!scheme) return null;
  const host = stripBrackets(rawParts[1]);
  const port = parseStrictPort(rawParts[2]);
  if (!isValidProxyHost(host) || port === null) return null;

  let username = "";
  let password = "";
  const rest = rawParts.slice(3);
  const positional: string[] = [];
  for (const item of rest) {
    const kv = item.match(/^([a-zA-Z_-]+)\s*=\s*(.+)$/);
    if (kv) {
      const k = kv[1].toLowerCase();
      const v = stripOuterWrapper(kv[2]);
      if (k === "username" || k === "user") username = v;
      else if (k === "password" || k === "pass") password = v;
    } else if (item) {
      positional.push(stripOuterWrapper(item));
    }
  }
  if (!username && positional.length >= 1) username = positional[0];
  if (!password && positional.length >= 2) password = positional[1];

  return {
    ok: true,
    fields: {
      scheme: scheme ?? fallbackScheme,
      host,
      port: String(port),
      username,
      password,
    },
    schemeExplicit: true,
    format: "surge",
  };
}

function parseDelimitedTokens(
  tokens: string[],
  fallbackScheme: ColabOneAssignProxyScheme,
): ColabOneAssignProxyParseResult | null {
  if (tokens.length < 2 || tokens.length > 5) return null;

  // 5 tokens: scheme host port user pass
  if (tokens.length === 5) {
    const scheme = normalizeSchemeToken(tokens[0]);
    const host = stripBrackets(tokens[1]);
    const port = parseStrictPort(tokens[2]);
    if (scheme && isValidProxyHost(host) && port !== null) {
      return {
        ok: true,
        fields: {
          scheme,
          host,
          port: String(port),
          username: tokens[3],
          password: tokens[4],
        },
        schemeExplicit: true,
        format: "delimited",
      };
    }
    return null;
  }

  // 4 tokens:
  //   a) host port user pass
  //   b) scheme host port user
  //   c) user pass host port
  if (tokens.length === 4) {
    const hostA = stripBrackets(tokens[0]);
    const portA = parseStrictPort(tokens[1]);
    if (isValidProxyHost(hostA) && portA !== null) {
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: hostA,
          port: String(portA),
          username: tokens[2],
          password: tokens[3],
        },
        schemeExplicit: false,
        format: "delimited",
      };
    }
    const schemeB = normalizeSchemeToken(tokens[0]);
    const hostB = stripBrackets(tokens[1]);
    const portB = parseStrictPort(tokens[2]);
    if (schemeB && isValidProxyHost(hostB) && portB !== null) {
      return {
        ok: true,
        fields: {
          scheme: schemeB,
          host: hostB,
          port: String(portB),
          username: tokens[3],
          password: "",
        },
        schemeExplicit: true,
        format: "delimited",
      };
    }
    const hostC = stripBrackets(tokens[2]);
    const portC = parseStrictPort(tokens[3]);
    if (looksLikeProxyHost(hostC) && portC !== null) {
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: hostC,
          port: String(portC),
          username: tokens[0],
          password: tokens[1],
        },
        schemeExplicit: false,
        format: "delimited",
      };
    }
    return null;
  }

  // 3 tokens:
  //   a) scheme host port
  //   b) host port user
  if (tokens.length === 3) {
    const schemeA = normalizeSchemeToken(tokens[0]);
    const hostA = stripBrackets(tokens[1]);
    const portA = parseStrictPort(tokens[2]);
    if (schemeA && isValidProxyHost(hostA) && portA !== null) {
      return {
        ok: true,
        fields: {
          scheme: schemeA,
          host: hostA,
          port: String(portA),
          username: "",
          password: "",
        },
        schemeExplicit: true,
        format: "delimited",
      };
    }
    const hostB = stripBrackets(tokens[0]);
    const portB = parseStrictPort(tokens[1]);
    if (isValidProxyHost(hostB) && portB !== null) {
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: hostB,
          port: String(portB),
          username: tokens[2],
          password: "",
        },
        schemeExplicit: false,
        format: "delimited",
      };
    }
    return null;
  }

  // 2 tokens:
  //   a) scheme + proxy-token (e.g. `socks5 proxyus.rola.vip:2000:user:pass`)
  //   b) host port
  if (tokens.length === 2) {
    const schemeA = normalizeSchemeToken(tokens[0]);
    if (schemeA) {
      const inner = parseSingleTokenNoScheme(tokens[1], schemeA);
      if (inner && inner.ok) {
        return {
          ok: true,
          fields: {
            ...inner.fields,
            scheme: schemeA,
          },
          schemeExplicit: true,
          format: "delimited",
        };
      }
    }
    const hostB = stripBrackets(tokens[0]);
    const portB = parseStrictPort(tokens[1]);
    if (isValidProxyHost(hostB) && portB !== null) {
      return {
        ok: true,
        fields: {
          scheme: fallbackScheme,
          host: hostB,
          port: String(portB),
          username: "",
          password: "",
        },
        schemeExplicit: false,
        format: "delimited",
      };
    }
  }

  return null;
}

/**
 * Parses a wide variety of proxy string formats into structured fields
 * (protocol, host, port, username, password).
 */
export function colabOneParseAssignProxyInput(
  raw: string,
  fallbackScheme: ColabOneAssignProxyScheme = "http",
): ColabOneAssignProxyParseResult {
  const text = stripOuterWrapper(String(raw ?? ""));
  if (!text) {
    return { ok: false, errorCode: "empty" };
  }

  // 1. JSON or inline YAML object
  const jsonRes = parseJsonOrInlineYamlObject(text, fallbackScheme);
  if (jsonRes) return jsonRes;

  // 2. curl command
  const curlRes = parseCurlCommand(text, fallbackScheme);
  if (curlRes) return curlRes;

  // 3. Env var assignment (http_proxy=..., export HTTPS_PROXY=...)
  const envRes = parseEnvAssignment(text, fallbackScheme);
  if (envRes) return envRes;

  // 4. Multi-line or single-line key-value block (Clash YAML / provider labels)
  const kvRes = parseKeyValueBlock(text, fallbackScheme);
  if (kvRes) return kvRes;

  // 5. Standard scheme://... URL (and scheme://host:port:user:pass)
  if (!text.includes("\n") && !/\s/.test(text) && text.includes("://")) {
    const urlRes = parseSchemeUrl(text);
    if (urlRes) return urlRes;
  }

  // 6. Single-token no-scheme formats (host:port:user:pass, user:pass@host:port,
  //    host:port@user:pass, scheme:host:port:user:pass, user:pass:host:port, host:port)
  if (!text.includes("\n") && !/\s/.test(text)) {
    const singleRes = parseSingleTokenNoScheme(text, fallbackScheme);
    if (singleRes) return singleRes;
    // Fullwidth colon fallback (e.g. `proxyus.rola.vip：2000：user：pass`) when no ASCII ':' is present
    if (text.includes("：") && !text.includes(":")) {
      const asciiColonRes = parseSingleTokenNoScheme(
        text.replace(/：/g, ":"),
        fallbackScheme,
      );
      if (asciiColonRes) return asciiColonRes;
    }
  }

  // 7. Surge comma-separated format
  if (!text.includes("\n")) {
    const surgeRes = parseSurgeLine(text, fallbackScheme);
    if (surgeRes) return surgeRes;
  }

  // 8. Delimited formats (tab, pipe, semicolon, comma, whitespace)
  if (!text.includes("\n")) {
    const delimiters: RegExp[] = [/\t+/, /\s*\|\s*/, /\s*;\s*/, /\s*,\s*/, /\s+/];
    for (const sep of delimiters) {
      const tokens = text
        .split(sep)
        .map((t) => stripOuterWrapper(t))
        .filter((t) => t.length > 0);
      if (tokens.length >= 2 && tokens.length <= 5) {
        const delimRes = parseDelimitedTokens(tokens, fallbackScheme);
        if (delimRes) return delimRes;
      }
    }
  }

  // 9. Multi-line fallback: pick the first line that parses as a proxy
  if (text.includes("\n")) {
    const lines = text
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    for (const line of lines) {
      const lineRes = colabOneParseAssignProxyInput(line, fallbackScheme);
      if (lineRes.ok) return lineRes;
    }
  }

  return { ok: false, errorCode: "unrecognized" };
}

/**
 * Returns true if text pasted into the Host input should be auto-parsed into
 * all proxy fields instead of inserted literally as a bare hostname.
 */
export function colabOneShouldAutoParseProxyPaste(
  raw: string,
  fallbackScheme: ColabOneAssignProxyScheme = "http",
): boolean {
  const text = stripOuterWrapper(String(raw ?? ""));
  if (!text) return false;
  // Bare domain, IPv4, or bare IPv6 -> keep as normal host paste
  if (
    !text.includes("\n") &&
    !/\s/.test(text) &&
    !text.includes("://") &&
    !text.includes("@") &&
    !text.includes(",") &&
    !text.includes("|") &&
    !text.includes(";") &&
    !text.includes("=") &&
    isValidProxyHost(text)
  ) {
    return false;
  }
  return colabOneParseAssignProxyInput(text, fallbackScheme).ok;
}

export function colabOneHasAssignProxyDraft(
  fields: ColabOneAssignProxyFields,
  quickInput = "",
): boolean {
  return Boolean(
    quickInput.trim() ||
      fields.host.trim() ||
      fields.port.trim() ||
      fields.username.trim() ||
      fields.password,
  );
}

/**
 * Validates structured proxy fields and constructs the canonical RFC 3986
 * proxy URL expected by Go's `assignproxy.ParseAssignProxy`.
 */
export function colabOneBuildAssignProxyUrl(
  fields: ColabOneAssignProxyFields,
): ColabOneAssignProxyBuildResult {
  const scheme = normalizeSchemeToken(fields.scheme) ?? "http";
  const rawHost = stripBrackets(fields.host.trim());
  const rawPort = fields.port.trim();
  const username = fields.username.trim();
  const password = fields.password;

  if (!rawHost) {
    return { ok: false, errorCode: "invalid_host" };
  }
  if (hasControlOrSpaceChars(rawHost) || !isValidProxyHost(rawHost)) {
    return { ok: false, errorCode: "invalid_host" };
  }

  let port = COLABONE_ASSIGN_PROXY_DEFAULT_PORTS[scheme];
  if (rawPort) {
    const parsedPort = parseStrictPort(rawPort);
    if (parsedPort === null) {
      return { ok: false, errorCode: "invalid_port" };
    }
    port = parsedPort;
  }

  if (hasControlCharsOnly(username) || hasControlCharsOnly(password)) {
    return { ok: false, errorCode: "control_chars" };
  }
  if (
    (scheme === "socks5" || scheme === "socks5h") &&
    (utf8ByteLength(username) > 255 || utf8ByteLength(password) > 255)
  ) {
    return { ok: false, errorCode: "socks5_credentials_too_long" };
  }

  const hostPort = `${formatHostForUrl(rawHost)}:${port}`;
  const hasAuth = Boolean(username || password);
  let netloc = hostPort;
  if (hasAuth) {
    const encUser = rfc3986Encode(username);
    if (password !== "") {
      netloc = `${encUser}:${rfc3986Encode(password)}@${hostPort}`;
    } else {
      netloc = `${encUser}@${hostPort}`;
    }
  }

  return {
    ok: true,
    url: `${scheme}://${netloc}`,
    maskedUrl: `${scheme}://${hostPort}`,
    scheme,
    host: rawHost,
    port,
    hasAuth,
  };
}
