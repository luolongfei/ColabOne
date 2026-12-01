// Apply theme, motion & locale before styles and Vue to avoid flash on launch.
(() => {
  let choice = "system";
  let motionChoice = "full";
  let storedLocale = "";
  try {
    choice = localStorage.getItem("colabone.appearance") || "system";
    motionChoice = localStorage.getItem("colabone.motion") || "full";
    const pathname = String(location.pathname || "");
    const localeKey =
      pathname === "/gallery" || pathname.startsWith("/gallery/")
        ? "colabone.gallery.locale"
        : pathname === "/share" || pathname.startsWith("/share/")
          ? "colabone.share.locale"
          : "colabone.locale";
    storedLocale = localStorage.getItem(localeKey) || "";
  } catch {}
  const dark =
    choice === "dark" ||
    (choice !== "light" &&
      matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
  const reducedMotion =
    motionChoice === "reduce" ||
    (motionChoice === "system" &&
      typeof matchMedia === "function" &&
      matchMedia("(prefers-reduced-motion: reduce)").matches);
  document.documentElement.dataset.motion = reducedMotion ? "reduce" : "full";
  try {
    const themeMeta = document.querySelector('meta[name="theme-color"]');
    if (themeMeta) {
      themeMeta.setAttribute("content", dark ? "#0b0c0e" : "#fafbfc");
    }
    const statusMeta = document.querySelector(
      'meta[name="apple-mobile-web-app-status-bar-style"]',
    );
    if (statusMeta) {
      statusMeta.setAttribute("content", dark ? "black-translucent" : "default");
    }
  } catch {}

  const matchLocale = (raw) => {
    const s = String(raw || "")
      .trim()
      .split(".")[0]
      .split("@")[0]
      .replace(/_/g, "-")
      .toLowerCase();
    if (!s) return "";
    if (
      s === "zh-hk" ||
      s.startsWith("zh-hk-") ||
      s === "zh-mo" ||
      s.startsWith("zh-mo-") ||
      s.startsWith("zh-hant-hk") ||
      s.startsWith("zh-hant-mo") ||
      s === "yue" ||
      s.startsWith("yue-")
    ) {
      return "zh-HK";
    }
    if (s === "zh-tw" || s.startsWith("zh-tw-") || s.startsWith("zh-hant")) {
      return "zh-TW";
    }
    if (
      s === "zh" ||
      s === "zh-cn" ||
      s.startsWith("zh-cn-") ||
      s === "zh-sg" ||
      s.startsWith("zh-sg-") ||
      s.startsWith("zh-hans") ||
      s.startsWith("zh-")
    ) {
      return "zh-CN";
    }
    if (s === "ja" || s.startsWith("ja-")) return "ja-JP";
    if (s === "ko" || s.startsWith("ko-")) return "ko-KR";
    if (s === "en" || s.startsWith("en-")) return "en-US";
    return "";
  };
  let lang = matchLocale(storedLocale);
  if (!lang) {
    const list =
      Array.isArray(navigator.languages) && navigator.languages.length
        ? navigator.languages
        : [navigator.language];
    for (const item of list) {
      const m = matchLocale(item);
      if (m) {
        lang = m;
        break;
      }
    }
  }
  document.documentElement.lang = lang || "en-US";
})();
