import { nextTick, onBeforeUnmount, ref, watch, type ComputedRef } from "vue";

interface ColabOneWorkflowDrag {
  key: string;
  name: string;
  target: string;
  after: boolean;
}

function dropTarget(grid: HTMLElement, source: string, x: number, y: number) {
  const hit = document.elementFromPoint(x, y);
  const card = hit?.closest<HTMLElement>("[data-workflow-entry-key]");
  if (card?.parentElement === grid) {
    return card.dataset.workflowEntryKey || "";
  }
  if (hit !== grid) return "";

  // A gap is the insertion point between its neighbors in row-major order.
  // The unfilled half of the last row is the end of the list.
  let previous = "";
  let passedSource = false;
  for (const child of grid.children) {
    const { top, left, bottom } = child.getBoundingClientRect();
    const key = child.getAttribute("data-workflow-entry-key") || "";
    if (y < top || (y <= bottom && x < left))
      return passedSource ? previous : key;
    if (key === source) passedSource = true;
    previous = key;
  }
  return previous;
}

export function useColabOneWorkflowOrder(
  visibleKeys: ComputedRef<string[]>,
  move: (source: string, target: string) => void,
) {
  const drag = ref<ColabOneWorkflowDrag | null>(null);
  const preview = ref<HTMLElement | null>(null);
  let cancel: (() => void) | undefined;
  let liveRegion: HTMLDivElement | null = null;

  function announceMove(handle: HTMLElement, nextIndex: number, total: number) {
    if (typeof document === "undefined" || !document.body) return;
    if (!liveRegion) {
      const el = document.createElement("div");
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      el.setAttribute("aria-atomic", "true");
      el.style.position = "fixed";
      el.style.width = "1px";
      el.style.height = "1px";
      el.style.padding = "0";
      el.style.margin = "-1px";
      el.style.overflow = "hidden";
      el.style.clip = "rect(0, 0, 0, 0)";
      el.style.whiteSpace = "nowrap";
      el.style.border = "0";
      document.body.appendChild(el);
      liveRegion = el;
    }
    const card = handle.closest<HTMLElement>("[data-workflow-entry-key]");
    const title =
      card
        ?.querySelector<HTMLElement>(
          ".co-comfy-wf-card-title, .co-comfy-workflow-title",
        )
        ?.textContent?.trim() ||
      handle.getAttribute("aria-label") ||
      "";
    liveRegion.textContent = "";
    void nextTick(() => {
      if (liveRegion) {
        liveRegion.textContent = title
          ? `${title}: ${nextIndex + 1} / ${total}`
          : `${nextIndex + 1} / ${total}`;
      }
    });
  }

  function start(event: PointerEvent, key: string, name: string) {
    if (event.button !== 0 || !event.isPrimary || cancel) return;
    const button = event.currentTarget as HTMLElement;
    const grid = button.closest<HTMLElement>(
      ".co-comfy-workflow-list.is-pinned",
    );
    if (!grid || visibleKeys.value.length < 2) return;
    const scroller = grid.closest<HTMLElement>(".co-content");
    const { pointerId, clientX: startX, clientY: startY } = event;
    let x = startX;
    let y = startY;
    let frame = 0;

    function scheduleUpdate() {
      if (drag.value && !frame) frame = requestAnimationFrame(update);
    }

    const update = () => {
      frame = 0;
      if (!drag.value) return;
      if (preview.value) {
        const left = Math.max(
          8,
          Math.min(x + 14, innerWidth - preview.value.offsetWidth - 8),
        );
        preview.value.style.transform = `translate3d(${left}px, ${Math.max(8, y - 44)}px, 0)`;
      }
      const target = dropTarget(grid, key, x, y);
      if (target !== drag.value.target) {
        drag.value.target = target === key ? "" : target;
        drag.value.after =
          visibleKeys.value.indexOf(target) > visibleKeys.value.indexOf(key);
      }
      // Scroll only until the first or last pinned row is in view.
      if (!scroller) return;
      const viewport = scroller.getBoundingClientRect();
      const bounds = grid.getBoundingClientRect();
      if (x < bounds.left || x > bounds.right) return;
      const edge = 48;
      const up = viewport.top + edge - y;
      const down = y - viewport.bottom + edge;
      if (up > 0 && bounds.top < viewport.top) {
        scroller.scrollTop -= Math.min(
          16,
          Math.ceil(up / 3),
          viewport.top - bounds.top,
        );
      } else if (down > 0 && bounds.bottom > viewport.bottom) {
        scroller.scrollTop += Math.min(
          16,
          Math.ceil(down / 3),
          bounds.bottom - viewport.bottom,
        );
      }
    };

    const onMove = (e: PointerEvent) => {
      if (e.pointerId !== pointerId) return;
      x = e.clientX;
      y = e.clientY;
      if (!drag.value) {
        if (Math.hypot(x - startX, y - startY) < 5) return;
        // Capture on the list only after the threshold so a normal card click still opens it.
        try {
          grid.setPointerCapture(pointerId);
        } catch {
          stop();
          return;
        }
        drag.value = { key, name, target: "", after: false };
      }
      scheduleUpdate();
    };

    const onEnd = (e: PointerEvent) => {
      if (e.pointerId !== pointerId) return;
      const target =
        drag.value && e.type === "pointerup"
          ? dropTarget(grid, key, e.clientX, e.clientY)
          : "";
      stop();
      if (target && target !== key) move(key, target);
    };

    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopImmediatePropagation();
        stop();
      }
    }

    function stop() {
      cancelAnimationFrame(frame);
      try {
        if (grid?.hasPointerCapture?.(pointerId)) {
          grid.releasePointerCapture(pointerId);
        }
      } catch {
        // Ignore if element is detached or pointer capture already ended.
      }
      scroller?.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      window.removeEventListener("blur", stop);
      window.removeEventListener("keydown", onKey, true);
      drag.value = null;
      cancel = undefined;
    }

    cancel = stop;
    scroller?.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    window.addEventListener("blur", stop);
    window.addEventListener("keydown", onKey, true);
  }

  function onKeydown(event: KeyboardEvent, key: string) {
    if (cancel || event.altKey || event.metaKey || event.ctrlKey) return;
    const keys = visibleKeys.value;
    const index = keys.indexOf(key);
    if (index < 0) return;
    const handle = event.currentTarget as HTMLElement;
    const steps: Record<string, number> = {
      ArrowUp: index - 1,
      ArrowLeft: index - 1,
      ArrowDown: index + 1,
      ArrowRight: index + 1,
      Home: 0,
      End: keys.length - 1,
    };
    const next = steps[event.key];
    if (next === undefined) return;
    event.preventDefault();
    event.stopPropagation();
    if (!keys[next] || next === index) return;
    move(key, keys[next]);
    announceMove(handle, next, keys.length);
    void nextTick(() => {
      handle.focus({ preventScroll: true });
      handle
        .closest("[data-workflow-entry-key]")
        ?.scrollIntoView({ block: "nearest" });
    });
  }

  // Snapshots refresh during a drag. Cancel only if the visible pin order changes.
  watch(visibleKeys, (keys, previous) => {
    if (
      cancel &&
      (keys.length !== previous.length ||
        keys.some((key, i) => key !== previous[i]))
    ) {
      cancel();
    }
  });
  onBeforeUnmount(() => {
    cancel?.();
    if (liveRegion) {
      liveRegion.remove();
      liveRegion = null;
    }
  });
  return { drag, preview, start, onKeydown };
}
