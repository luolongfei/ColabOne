import { createApp } from "vue";
import "ant-design-vue/dist/reset.css";
import "./style.css";
import "./mobile.css";
import { installColabOneWindowFocusGuard } from "./colabOneFocusGuard";
import { installColabOneMobileSafariGuard } from "./colabOneMobileSafariGuard";
import { isColabOneDesktopRuntime } from "./colabOneWebConsole";
import {
  colabOneOutputShareMode,
  isColabOneOutputSharePath,
} from "./colabOneOutputShare";
import {
  colabOneWorkflowShareMode,
  isColabOneWorkflowSharePath,
} from "./colabOneWorkflowShare";

const windowFocusGuard = installColabOneWindowFocusGuard();
installColabOneMobileSafariGuard();

// Dismiss open Ant Design Popconfirm on Escape before the event reaches any
// parent modal/drawer Escape listener (preventing accidental modal closure).
window.addEventListener(
  "keydown",
  (event: KeyboardEvent) => {
    if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) {
      return;
    }
    const popconfirms = document.querySelectorAll<HTMLElement>(
      ".ant-popconfirm:not(.ant-popover-hidden)",
    );
    let topmost: HTMLElement | null = null;
    for (let i = popconfirms.length - 1; i >= 0; i -= 1) {
      const el = popconfirms[i];
      if (el.getAttribute("data-co-safari-inert-popup") === "1") continue;
      const cs = window.getComputedStyle(el);
      if (
        cs.display === "none" ||
        cs.visibility === "hidden" ||
        cs.pointerEvents === "none" ||
        Number.parseFloat(cs.opacity || "1") <= 0.01
      ) {
        continue;
      }
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        topmost = el;
        break;
      }
    }
    if (!topmost) return;

    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();

    const cancelBtn = topmost.querySelector<HTMLButtonElement>(
      ".ant-popconfirm-buttons .ant-btn:not(.ant-btn-primary):not(.ant-btn-dangerous):not(:disabled)",
    );
    if (cancelBtn) {
      cancelBtn.click();
    } else {
      document.body?.dispatchEvent(
        new MouseEvent("mousedown", { bubbles: true, cancelable: true }),
      );
    }
  },
  { capture: true },
);

// ColabOne auto-hiding 4px capsule scrollbar activator.
// Skip on touch-only devices (iOS Safari / Telegram WKWebView / Android) which
// use native overlay scrollbars; mutating data-scrolling mid-scroll triggers
// WebKit universal-selector style invalidations and CoreAnimation tile tearing.
const touchOnlyScrollbarMq =
  typeof window.matchMedia === "function"
    ? window.matchMedia("(hover: none) and (pointer: coarse)")
    : null;
const scrollTimers = new WeakMap<Element, ReturnType<typeof setTimeout>>();
window.addEventListener(
  "scroll",
  (event) => {
    if (touchOnlyScrollbarMq?.matches) return;
    const target = event.target;
    const el =
      target instanceof Element
        ? target
        : document.scrollingElement || document.documentElement;
    if (!el) return;
    if (el.getAttribute("data-scrolling") !== "true") {
      el.setAttribute("data-scrolling", "true");
    }
    const prev = scrollTimers.get(el);
    if (prev) clearTimeout(prev);
    scrollTimers.set(
      el,
      setTimeout(() => {
        el.removeAttribute("data-scrolling");
        scrollTimers.delete(el);
      }, 900),
    );
  },
  { capture: true, passive: true },
);

const view = new URLSearchParams(window.location.search).get("view");
const isOutputShareRoute =
  !isColabOneDesktopRuntime() &&
  isColabOneOutputSharePath(window.location.pathname);
const isWorkflowShareRoute =
  !isColabOneDesktopRuntime() &&
  !isOutputShareRoute &&
  isColabOneWorkflowSharePath(window.location.pathname);
if (isOutputShareRoute) {
  colabOneOutputShareMode.value = true;
} else if (isWorkflowShareRoute) {
  colabOneWorkflowShareMode.value = true;
}
const loadRoot = isOutputShareRoute
  ? () => import("./ColabOneOutputShareApp.vue")
  : isWorkflowShareRoute
    ? () => import("./ColabOneWorkflowShareApp.vue")
    : view === "logs"
      ? () => import("./LogWindow.vue")
      : () => import("./App.vue");

function colabOneMountRecoveryNotice(err: unknown) {
  const host = document.getElementById("app");
  if (!host) return;

  const rawLang = (
    document.documentElement.lang ||
    navigator.language ||
    "en-US"
  )
    .trim()
    .replace(/_/g, "-")
    .toLowerCase();
  const recoveryCopy = (() => {
    if (rawLang.startsWith("zh-hk") || rawLang.startsWith("zh-mo") || rawLang.startsWith("yue")) {
      return {
        title: "介面載入失敗",
        desc: "應用資源未能完成載入，請點擊下方按鈕重新載入。",
        reload: "重新載入",
      };
    }
    if (rawLang.startsWith("zh-tw") || rawLang.startsWith("zh-hant")) {
      return {
        title: "介面載入失敗",
        desc: "應用程式資源未能完成載入，請點擊下方按鈕重新載入。",
        reload: "重新載入",
      };
    }
    if (rawLang.startsWith("zh")) {
      return {
        title: "界面加载失败",
        desc: "应用资源未能完成加载，请点击下方按钮重新加载。",
        reload: "重新加载",
      };
    }
    if (rawLang.startsWith("ja")) {
      return {
        title: "画面の読み込みに失敗しました",
        desc: "アプリのリソースを読み込めませんでした。下のボタンから再読み込みしてください。",
        reload: "再読み込み",
      };
    }
    if (rawLang.startsWith("ko")) {
      return {
        title: "인터페이스 로드 실패",
        desc: "애플리케이션 리소스를 불러오지 못했습니다. 아래 버튼을 눌러 새로 고쳐 주세요.",
        reload: "새로 고침",
      };
    }
    return {
      title: "Failed to load interface",
      desc: "The application view could not be loaded. Click below to reload.",
      reload: "Reload",
    };
  })();

  const wrap = document.createElement("div");
  wrap.setAttribute("role", "alert");
  wrap.style.height = "100%";
  wrap.style.display = "flex";
  wrap.style.flexDirection = "column";
  wrap.style.alignItems = "center";
  wrap.style.overflowY = "auto";
  wrap.style.padding =
    "max(24px, env(safe-area-inset-top)) max(20px, env(safe-area-inset-right)) max(24px, env(safe-area-inset-bottom)) max(20px, env(safe-area-inset-left))";
  wrap.style.boxSizing = "border-box";
  wrap.style.background = "var(--co-canvas, #fafbfc)";
  wrap.style.color = "var(--co-text, #111827)";

  const card = document.createElement("div");
  card.style.maxWidth = "420px";
  card.style.width = "100%";
  card.style.margin = "auto";
  card.style.boxSizing = "border-box";
  card.style.padding = "24px";
  card.style.borderRadius = "var(--co-radius-md, 12px)";
  card.style.background = "var(--co-surface, #ffffff)";
  card.style.border = "1px solid var(--co-border, #e5e7eb)";
  card.style.boxShadow =
    "var(--co-card-shadow, 0 1px 3px rgba(15, 23, 42, 0.08))";
  card.style.textAlign = "center";

  const title = document.createElement("h1");
  title.textContent = recoveryCopy.title;
  title.style.margin = "0 0 8px";
  title.style.fontSize = "16px";
  title.style.fontWeight = "600";

  const desc = document.createElement("p");
  desc.textContent = recoveryCopy.desc;
  desc.style.margin = "0 0 16px";
  desc.style.fontSize = "13px";
  desc.style.color = "var(--co-secondary-text, #4b5563)";

  const detailText =
    err instanceof Error ? err.message : typeof err === "string" ? err : "";
  if (detailText.trim()) {
    const detail = document.createElement("p");
    detail.textContent = detailText.trim().slice(0, 240);
    detail.style.margin = "0 0 16px";
    detail.style.fontSize = "12px";
    detail.style.fontFamily = "var(--co-font-mono, monospace)";
    detail.style.color = "var(--co-muted, #6b7280)";
    detail.style.wordBreak = "break-word";
    card.appendChild(title);
    card.appendChild(desc);
    card.appendChild(detail);
  } else {
    card.appendChild(title);
    card.appendChild(desc);
  }

  const button = document.createElement("button");
  button.type = "button";
  button.textContent = recoveryCopy.reload;
  button.style.padding = "8px 18px";
  button.style.border = "none";
  button.style.borderRadius = "var(--co-radius, 10px)";
  button.style.background = "var(--co-accent-solid, #2563eb)";
  button.style.color = "var(--co-on-accent, #ffffff)";
  button.style.fontSize = "13px";
  button.style.fontWeight = "500";
  button.style.cursor = "pointer";
  button.addEventListener("click", () => {
    window.location.reload();
  });

  card.appendChild(button);
  wrap.appendChild(card);
  host.replaceChildren(wrap);
}

async function colabOneLoadRootWithRetry() {
  try {
    return await loadRoot();
  } catch {
    await new Promise<void>((resolve) => setTimeout(resolve, 250));
    return await loadRoot();
  }
}

void colabOneLoadRootWithRetry()
  .then(({ default: Root }) => {
    createApp(Root).mount("#app");
    windowFocusGuard.onMounted();
  })
  .catch((err) => {
    console.error("[ColabOne] Failed to bootstrap root view:", err);
    colabOneMountRecoveryNotice(err);
  });
