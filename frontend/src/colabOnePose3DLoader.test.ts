import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ColabOnePose3DLoadError,
  colabOneLoadPose3DModule,
  diagnoseColabOnePose3DLoadError,
  isColabOneSyntaxLoadError,
  resetColabOnePose3DLoaderState,
} from "./colabOnePose3DLoader";

interface FakeLinkElement {
  rel: string;
  href: string;
  crossOrigin?: string | null;
  removed: boolean;
  listeners: Map<string, Array<() => void>>;
  getAttribute(name: string): string | null;
  addEventListener(type: string, cb: () => void): void;
  removeEventListener(type: string, cb: () => void): void;
  remove(): void;
  dispatch(type: "load" | "error"): void;
}

function createFakeLink(initial?: Partial<{ rel: string; href: string; crossOrigin: string | null }>): FakeLinkElement {
  const link: FakeLinkElement = {
    rel: initial?.rel ?? "",
    href: initial?.href ?? "",
    crossOrigin: initial?.crossOrigin,
    removed: false,
    listeners: new Map(),
    getAttribute(name: string): string | null {
      if (name === "href") return link.href;
      if (name === "rel") return link.rel;
      if (name === "crossorigin") return link.crossOrigin ?? null;
      return null;
    },
    addEventListener(type: string, cb: () => void) {
      const arr = link.listeners.get(type) ?? [];
      arr.push(cb);
      link.listeners.set(type, arr);
    },
    removeEventListener(type: string, cb: () => void) {
      const arr = link.listeners.get(type) ?? [];
      link.listeners.set(
        type,
        arr.filter((fn) => fn !== cb),
      );
    },
    remove() {
      link.removed = true;
    },
    dispatch(type: "load" | "error") {
      const arr = [...(link.listeners.get(type) ?? [])];
      for (const cb of arr) cb();
    },
  };
  return link;
}

interface FakeBrowserEnv {
  win: Window;
  doc: Document;
  links: FakeLinkElement[];
  appendedLinks: FakeLinkElement[];
  dispatchPreloadError(payload: unknown): Event;
}

function createFakeBrowserEnv(options?: {
  href?: string;
  entryScriptSrc?: string;
  initialLinks?: Array<{ rel: string; href: string; crossOrigin?: string | null }>;
  onAppendLink?: (link: FakeLinkElement) => void;
}): FakeBrowserEnv {
  const url = new URL(options?.href ?? "https://colab.example.com/share");
  const links: FakeLinkElement[] = (options?.initialLinks ?? []).map((item) =>
    createFakeLink(item),
  );
  const appendedLinks: FakeLinkElement[] = [];
  const winListeners = new Map<string, Array<(ev: Event) => void>>();

  const removeFromList = (target: FakeLinkElement) => {
    const idx = links.indexOf(target);
    if (idx >= 0) links.splice(idx, 1);
  };
  for (const existing of links) {
    const origRemove = existing.remove.bind(existing);
    existing.remove = () => {
      origRemove();
      removeFromList(existing);
    };
  }

  const entryScriptSrc = options?.entryScriptSrc ?? "./assets/index-OLDHASH.js";
  const fakeScripts = entryScriptSrc
    ? [
        {
          src: new URL(entryScriptSrc, url.href).href,
          getAttribute(name: string) {
            return name === "src" ? entryScriptSrc : null;
          },
        },
      ]
    : [];

  const doc = {
    head: {
      appendChild(child: FakeLinkElement) {
        const origRemove = child.remove.bind(child);
        child.remove = () => {
          origRemove();
          removeFromList(child);
        };
        links.push(child);
        appendedLinks.push(child);
        options?.onAppendLink?.(child);
        return child;
      },
    },
    getElementsByTagName(tag: string) {
      return tag.toLowerCase() === "link" ? links : [];
    },
    querySelectorAll(selector: string) {
      if (selector.includes("script")) return fakeScripts;
      return [];
    },
    createElement(tag: string) {
      if (tag.toLowerCase() === "link") {
        return createFakeLink();
      }
      throw new Error(`Unexpected tag: ${tag}`);
    },
  } as unknown as Document;

  const win = {
    location: {
      protocol: url.protocol,
      origin: url.origin,
      href: url.href,
      pathname: url.pathname,
    },
    addEventListener(type: string, cb: (ev: Event) => void) {
      const arr = winListeners.get(type) ?? [];
      arr.push(cb);
      winListeners.set(type, arr);
    },
    removeEventListener(type: string, cb: (ev: Event) => void) {
      const arr = winListeners.get(type) ?? [];
      winListeners.set(
        type,
        arr.filter((fn) => fn !== cb),
      );
    },
  } as unknown as Window;

  return {
    win,
    doc,
    links,
    appendedLinks,
    dispatchPreloadError(payload: unknown) {
      const ev = new Event("vite:preloadError", { cancelable: true });
      Object.assign(ev, { payload });
      for (const cb of [...(winListeners.get("vite:preloadError") ?? [])]) {
        cb(ev);
      }
      return ev;
    },
  };
}

function makeFakeResponse(init: { status: number; url?: string; text?: string }): Response {
  return {
    status: init.status,
    ok: init.status >= 200 && init.status < 300,
    url: init.url ?? "",
    text: async () => init.text ?? "",
  } as unknown as Response;
}

describe("colabOnePose3DLoader", () => {
  let consoleErrorSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    resetColabOnePose3DLoaderState();
    consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    consoleErrorSpy.mockRestore();
  });

  it("loads immediately on happy path without probing network", async () => {
    const env = createFakeBrowserEnv();
    const fetchFn = vi.fn();
    const fakeMod = { default: { name: "ColabOnePose3DModal" } };

    const result = await colabOneLoadPose3DModule(async () => fakeMod, {
      win: env.win,
      doc: env.doc,
      fetchFn: fetchFn as unknown as typeof fetch,
      retryDelayMs: 0,
    });

    expect(result).toBe(fakeMod);
    expect(fetchFn).not.toHaveBeenCalled();
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });

  it("auto-retries once on transient dynamic import error and succeeds", async () => {
    const env = createFakeBrowserEnv();
    const fetchFn = vi.fn();
    const fakeMod = { default: { name: "ColabOnePose3DModal" } };
    let attempts = 0;

    const result = await colabOneLoadPose3DModule(
      async () => {
        attempts += 1;
        if (attempts === 1) {
          const error = new TypeError(
            "Failed to fetch dynamically imported module: https://colab.example.com/assets/vendor-three-abc123.js",
          );
          expect(env.dispatchPreloadError(error).defaultPrevented).toBe(false);
          throw error;
        }
        return fakeMod;
      },
      {
        win: env.win,
        doc: env.doc,
        fetchFn: fetchFn as unknown as typeof fetch,
        retryDelayMs: 1,
      },
    );

    expect(result).toBe(fakeMod);
    expect(attempts).toBe(2);
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("repairs failed Vite CSS preload by re-injecting stylesheet without crossOrigin and with retry query", async () => {
    const cssUrl = "https://colab.example.com/assets/ColabOnePose3DModal-css123.css";
    const env = createFakeBrowserEnv({
      initialLinks: [
        {
          rel: "stylesheet",
          href: cssUrl,
          crossOrigin: "anonymous",
        },
      ],
      onAppendLink(link) {
        queueMicrotask(() => link.dispatch("load"));
      },
    });
    const fakeMod = { default: { name: "ColabOnePose3DModal" } };
    let attempts = 0;

    const result = await colabOneLoadPose3DModule(
      async () => {
        attempts += 1;
        if (attempts === 1) {
          const cssErr = new Error(`Unable to preload CSS for ${cssUrl}`);
          env.dispatchPreloadError(cssErr);
          throw cssErr;
        }
        return fakeMod;
      },
      {
        win: env.win,
        doc: env.doc,
        retryDelayMs: 1,
        stylesheetTimeoutMs: 500,
      },
    );

    expect(result).toBe(fakeMod);
    expect(attempts).toBe(2);
    expect(env.appendedLinks.length).toBe(1);
    const repaired = env.appendedLinks[0];
    expect(repaired.rel).toBe("stylesheet");
    expect(repaired.crossOrigin).toBeUndefined();
    expect(repaired.href).toBe(`${cssUrl}?_co_retry=1`);
    // The stale crossorigin stylesheet link should have been removed.
    expect(env.links.length).toBe(1);
    expect(env.links[0]).toBe(repaired);
  });

  it("repairs CSS before returning when Vite continues the import after a prevented preload error", async () => {
    const cssUrl = "https://colab.example.com/assets/ColabOnePose3DModal-current.css";
    let stylesLoaded = false;
    const env = createFakeBrowserEnv({
      onAppendLink(link) {
        queueMicrotask(() => {
          stylesLoaded = true;
          link.dispatch("load");
        });
      },
    });
    const fakeMod = { default: { name: "ColabOnePose3DModal" } };
    const loader = vi.fn(async () => {
      const event = env.dispatchPreloadError(new Error(`Unable to preload CSS for ${cssUrl}`));
      if (!event.defaultPrevented) throw new Error("CSS preload aborted module import");
      expect(stylesLoaded).toBe(false);
      return fakeMod;
    });
    const result = await colabOneLoadPose3DModule(loader, {
      win: env.win,
      doc: env.doc,
      retryDelayMs: 0,
      stylesheetTimeoutMs: 500,
    });
    expect(result).toBe(fakeMod);
    expect(loader).toHaveBeenCalledTimes(1);
    expect(stylesLoaded).toBe(true);
    expect(env.appendedLinks[0].href).toBe(`${cssUrl}?_co_retry=1`);
  });

  it("fails fast without retry on SyntaxError and classifies as unsupported_browser", async () => {
    expect(isColabOneSyntaxLoadError(new SyntaxError("Unexpected token '{'"))).toBe(true);
    expect(
      isColabOneSyntaxLoadError(new Error("SyntaxError: Unexpected token '{' in static block")),
    ).toBe(true);

    const env = createFakeBrowserEnv();
    const fetchFn = vi.fn();
    let attempts = 0;

    await expect(
      colabOneLoadPose3DModule(
        async () => {
          attempts += 1;
          throw new SyntaxError("Unexpected token '{'");
        },
        {
          win: env.win,
          doc: env.doc,
          fetchFn: fetchFn as unknown as typeof fetch,
          retryDelayMs: 1,
        },
      ),
    ).rejects.toSatisfy((err: unknown) => {
      return (
        err instanceof ColabOnePose3DLoadError &&
        err.kind === "unsupported_browser" &&
        err.needsReload === false
      );
    });

    expect(attempts).toBe(1);
    expect(fetchFn).not.toHaveBeenCalled();
    expect(consoleErrorSpy).toHaveBeenCalledTimes(1);
  });

  it("classifies 404 asset HEAD probe as stale_bundle with needsReload=true", async () => {
    const env = createFakeBrowserEnv();
    const fetchFn = vi.fn(async () => makeFakeResponse({ status: 404 }));

    await expect(
      colabOneLoadPose3DModule(
        async () => {
          throw new TypeError(
            "Failed to fetch dynamically imported module: https://colab.example.com/assets/ColabOnePose3DModal-OLD.js",
          );
        },
        {
          win: env.win,
          doc: env.doc,
          fetchFn: fetchFn as unknown as typeof fetch,
          retryDelayMs: 0,
        },
      ),
    ).rejects.toSatisfy((err: unknown) => {
      return (
        err instanceof ColabOnePose3DLoadError &&
        err.kind === "stale_bundle" &&
        err.needsReload === true
      );
    });

    expect(fetchFn).toHaveBeenCalledWith(
      "https://colab.example.com/assets/ColabOnePose3DModal-OLD.js",
      expect.objectContaining({
        method: "HEAD",
        credentials: "same-origin",
        cache: "no-store",
      }),
    );
  });

  it("detects stale_bundle via entry HTML script hash drift for Safari-style opaque module errors", async () => {
    const env = createFakeBrowserEnv({
      href: "https://colab.example.com/share",
      entryScriptSrc: "./assets/index-OLDHASH.js",
    });
    const fetchFn = vi.fn(async (url: string) => {
      expect(url).toBe("/share");
      return makeFakeResponse({
        status: 200,
        url: "https://colab.example.com/share",
        text: `<!doctype html><html><head><script type="module" crossorigin src="./assets/index-NEWHASH.js"></script></head><body></body></html>`,
      });
    });

    const info = await diagnoseColabOnePose3DLoadError(
      new TypeError("Importing a module script failed."),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: fetchFn as unknown as typeof fetch,
      },
    );

    expect(info.kind).toBe("stale_bundle");
    expect(info.needsReload).toBe(true);
    expect(fetchFn).toHaveBeenCalledTimes(1);
  });

  it("classifies 401 asset HEAD probe and login redirect as auth_expired", async () => {
    const env = createFakeBrowserEnv({ href: "https://colab.example.com/" });

    const asset401Fetch = vi.fn(async () => makeFakeResponse({ status: 401 }));
    const info401 = await diagnoseColabOnePose3DLoadError(
      new TypeError(
        "Failed to fetch dynamically imported module: https://colab.example.com/assets/ColabOnePose3DModal-abc.js",
      ),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: asset401Fetch as unknown as typeof fetch,
      },
    );
    expect(info401.kind).toBe("auth_expired");
    expect(info401.needsReload).toBe(true);

    const loginRedirectFetch = vi.fn(async () =>
      makeFakeResponse({
        status: 200,
        url: "https://colab.example.com/_colabone_web/login",
        text: "<html>login</html>",
      }),
    );
    const infoRedirect = await diagnoseColabOnePose3DLoadError(
      new TypeError("Importing a module script failed."),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: loginRedirectFetch as unknown as typeof fetch,
      },
    );
    expect(infoRedirect.kind).toBe("auth_expired");
    expect(infoRedirect.needsReload).toBe(true);
  });

  it("classifies 502 or network fetch errors as network without forcing reload", async () => {
    const env = createFakeBrowserEnv();
    const fetch502 = vi.fn(async () => makeFakeResponse({ status: 502 }));

    const info502 = await diagnoseColabOnePose3DLoadError(
      new TypeError(
        "Failed to fetch dynamically imported module: https://colab.example.com/assets/vendor-three-abc.js",
      ),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: fetch502 as unknown as typeof fetch,
      },
    );
    expect(info502.kind).toBe("network");
    expect(info502.needsReload).toBe(false);

    const fetchReject = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    const infoOffline = await diagnoseColabOnePose3DLoadError(
      new TypeError("Importing a module script failed."),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: fetchReject as unknown as typeof fetch,
      },
    );
    expect(infoOffline.kind).toBe("network");
    expect(infoOffline.needsReload).toBe(false);
  });

  it("ignores cross-origin URLs in error messages and never probes external hosts", async () => {
    const env = createFakeBrowserEnv({ href: "https://colab.example.com/share" });
    const probedUrls: string[] = [];
    const fetchFn = vi.fn(async (url: string) => {
      probedUrls.push(String(url));
      return makeFakeResponse({
        status: 200,
        url: "https://colab.example.com/share",
        text: `<html><script type="module" src="./assets/index-OLDHASH.js"></script></html>`,
      });
    });

    await diagnoseColabOnePose3DLoadError(
      new TypeError(
        "Failed to fetch dynamically imported module: https://evil.example.net/assets/ColabOnePose3DModal-1.js",
      ),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: fetchFn as unknown as typeof fetch,
      },
    );

    expect(probedUrls).toEqual(["/share"]);
    expect(probedUrls.some((u) => u.includes("evil.example.net"))).toBe(false);
  });

  it("still records and repairs failed CSS preload even if first attempt is cancelled mid-load", async () => {
    const cssUrl = "https://colab.example.com/assets/ColabOnePose3DModal-cancel1.css";
    const env = createFakeBrowserEnv({
      initialLinks: [
        {
          rel: "stylesheet",
          href: cssUrl,
          crossOrigin: "anonymous",
        },
      ],
      onAppendLink(link) {
        queueMicrotask(() => link.dispatch("load"));
      },
    });
    const fakeMod = { default: { name: "ColabOnePose3DModal" } };
    let cancelled = false;

    // First attempt: Vite fails CSS preload (poisoning Vite's seen-set) and caller cancels immediately.
    await expect(
      colabOneLoadPose3DModule(
        async () => {
          const cssErr = new Error(`Unable to preload CSS for ${cssUrl}`);
          env.dispatchPreloadError(cssErr);
          cancelled = true;
          throw cssErr;
        },
        {
          win: env.win,
          doc: env.doc,
          isCancelled: () => cancelled,
          retryDelayMs: 1,
          stylesheetTimeoutMs: 500,
        },
      ),
    ).rejects.toThrow("Unable to preload CSS");

    // No repair link was injected while cancelled.
    expect(env.appendedLinks.length).toBe(0);

    // Second attempt: caller re-opens drawer; loader must pre-repair the poisoned stylesheet before returning.
    const result = await colabOneLoadPose3DModule(async () => fakeMod, {
      win: env.win,
      doc: env.doc,
      isCancelled: () => false,
      retryDelayMs: 1,
      stylesheetTimeoutMs: 500,
    });

    expect(result).toBe(fakeMod);
    expect(env.appendedLinks.length).toBe(1);
    expect(env.appendedLinks[0].href).toBe(`${cssUrl}?_co_retry=1`);
    expect(env.appendedLinks[0].crossOrigin).toBeUndefined();
  });

  it("detects entry script hash drift even when another module script precedes index-*.js", async () => {
    const env = createFakeBrowserEnv({
      href: "https://colab.example.com/",
      entryScriptSrc: "./assets/index-OLDHASH.js",
    });
    const fetchFn = vi.fn(async () =>
      makeFakeResponse({
        status: 200,
        url: "https://colab.example.com/",
        text: `<!doctype html><html><head><script type="module" src="./assets/polyfill-123.js"></script><script crossorigin src="./assets/index-NEWHASH2.js" type="module"></script></head></html>`,
      }),
    );

    const info = await diagnoseColabOnePose3DLoadError(
      new TypeError("Importing a module script failed."),
      [],
      {
        win: env.win,
        doc: env.doc,
        fetchFn: fetchFn as unknown as typeof fetch,
      },
    );

    expect(info.kind).toBe("stale_bundle");
    expect(info.needsReload).toBe(true);
  });
});
