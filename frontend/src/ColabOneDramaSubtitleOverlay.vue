<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  colabOneDramaResolveCssFont,
  colabOneDramaSubtitleHeight,
  colabOneFindActiveSubtitleCue,
  type ColabOneDramaSubtitleCue,
  type ColabOneDramaSubtitleStyle,
} from "./colabOneDramaSubtitles";
import { colabOneLayoutDramaCue } from "./colabOneDramaSubtitleText";

const props = defineProps<{
  cues: ColabOneDramaSubtitleCue[];
  styleConfig: ColabOneDramaSubtitleStyle;
  format: "9:16" | "16:9";
  currentTimeMs: number;
  visible: boolean;
  showSafeZone?: boolean;
}>();

const host = ref<HTMLElement>();
const box = ref({ left: 0, top: 0, width: 0, height: 0 });
let observer: ResizeObserver | undefined;

function measure() {
  const el = host.value;
  if (!el) return;
  const cw = el.clientWidth;
  const ch = el.clientHeight;
  if (!cw || !ch) return;
  // Native drafts and finals use 480x832 and 768x1344 rather than exact 9:16.
  const video = el.parentElement?.querySelector("video");
  const targetRatio = video?.videoWidth && video.videoHeight
    ? video.videoWidth / video.videoHeight
    : props.format === "9:16" ? 9 / 16 : 16 / 9;
  const containerRatio = cw / ch;
  let width = cw;
  let height = ch;
  if (containerRatio > targetRatio) {
    height = ch;
    width = ch * targetRatio;
  } else {
    width = cw;
    height = cw / targetRatio;
  }
  box.value = {
    left: (cw - width) / 2,
    top: (ch - height) / 2,
    width,
    height,
  };
}

onMounted(() => {
  host.value?.parentElement?.addEventListener("loadedmetadata", measure, true);
  measure();
  if (typeof ResizeObserver !== "undefined" && host.value) {
    observer = new ResizeObserver(measure);
    observer.observe(host.value);
  }
});
watch(() => props.format, measure);
onBeforeUnmount(() => {
  host.value?.parentElement?.removeEventListener("loadedmetadata", measure, true);
  observer?.disconnect();
});

const active = computed(() =>
  props.visible
    ? colabOneFindActiveSubtitleCue(props.cues, props.currentTimeMs)
    : null,
);
const currentCue = computed(() => active.value?.cue);
const layout = computed(() => currentCue.value
  ? colabOneLayoutDramaCue(currentCue.value, props.styleConfig, props.format)
  : null);

const scale = computed(() => {
  const shortEdge = Math.min(box.value.width, box.value.height);
  return shortEdge > 0 ? shortEdge / 1080 : 0.4;
});

function hexToRgba(hex: string, alpha: number) {
  const clean = (hex || "#0B0D14").replace(/^#/, "");
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return `rgba(11, 13, 20, ${alpha})`;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${Math.max(0, Math.min(1, alpha))})`;
}

function outlineShadow(color: string, widthPx: number, shadowPx: number) {
  const shadows: string[] = [];
  if (widthPx > 0.2) {
    const r = Math.min(10, widthPx);
    const steps = 12;
    for (let i = 0; i < steps; i += 1) {
      const a = (i / steps) * Math.PI * 2;
      shadows.push(
        `${(Math.cos(a) * r).toFixed(2)}px ${(Math.sin(a) * r).toFixed(2)}px 0 ${color}`,
      );
    }
  }
  if (shadowPx > 0.2) {
    shadows.push(
      `${shadowPx.toFixed(2)}px ${(shadowPx * 1.15).toFixed(2)}px ${(shadowPx * 1.4).toFixed(2)}px rgba(0, 0, 0, 0.72)`,
    );
  }
  return shadows.join(", ") || "none";
}

const frameStyle = computed(() => ({
  left: `${box.value.left}px`,
  top: `${box.value.top}px`,
  width: `${box.value.width}px`,
  height: `${box.value.height}px`,
}));

const cueAnchorStyle = computed(() => ({
  bottom: `${props.styleConfig.marginVPct}%`,
  paddingLeft: props.format === "9:16" ? "6%" : "5.5%",
  paddingRight: props.format === "9:16" ? "6%" : "5.5%",
}));

const textBoxStyle = computed(() => {
  const st = props.styleConfig;
  const sc = scale.value;
  const fontPx = st.fontSize * sc;
  const strokePx = st.bgEnabled ? 0 : st.outlineWidth * sc;
  const shadowPx = st.bgEnabled ? 0 : st.shadowDepth * sc;
  return {
    fontFamily: colabOneDramaResolveCssFont(st),
    lineHeight: Math.max(1.32, colabOneDramaSubtitleHeight(st, props.format)),
    fontSize: `${fontPx.toFixed(2)}px`,
    fontWeight: st.bold ? 700 : 500,
    fontStyle: st.italic ? "italic" : "normal",
    letterSpacing: `${(st.letterSpacing * sc).toFixed(2)}px`,
    color: st.primaryColor,
    textShadow: outlineShadow(st.outlineColor, strokePx, shadowPx),
    backgroundColor: st.bgEnabled
      ? hexToRgba(st.bgColor, st.bgOpacity)
      : "transparent",
    padding: st.bgEnabled
      ? `${Math.max(3, 8 * sc).toFixed(1)}px ${Math.max(6, 16 * sc).toFixed(1)}px`
      : "0px",
    borderRadius: st.bgEnabled ? `${Math.max(4, 12 * sc).toFixed(1)}px` : "0px",
  };
});

function wordStyle(index: number, emphasis?: boolean) {
  const st = props.styleConfig;
  const cur = active.value;
  if (!cur) return {};
  const mode = st.highlightMode;
  if (mode === "karaoke_fill") {
    if (index < cur.activeWordIndex) {
      return {
        color: st.highlightColor,
        ...(emphasis ? { transform: "scale(1.07)" } : {}),
      };
    }
    if (index === cur.activeWordIndex) {
      const pct = Math.round(cur.wordProgress * 100);
      return {
        backgroundImage: `linear-gradient(90deg, ${st.highlightColor} 0%, ${st.highlightColor} ${pct}%, ${st.primaryColor} ${pct}%, ${st.primaryColor} 100%)`,
        WebkitBackgroundClip: "text",
        backgroundClip: "text",
        color: "transparent",
        textShadow: "none",
        filter: st.bgEnabled
          ? undefined
          : `drop-shadow(0 0 ${Math.max(1, st.outlineWidth * scale.value * 0.6).toFixed(1)}px ${st.outlineColor})`,
        ...(emphasis ? { transform: "scale(1.07)" } : {}),
      };
    }
    return {};
  }
  if (mode === "karaoke_pop") {
    if (index === cur.activeWordIndex && cur.wordProgress < 1) {
      return {
        color: st.highlightColor,
        transform: "scale(1.1)",
      };
    }
    if (emphasis) return { color: st.highlightColor };
    return {};
  }
  if (emphasis) {
    return {
      color: st.highlightColor,
      transform: "scale(1.06)",
    };
  }
  return {};
}
</script>

<template>
  <div ref="host" class="co-sub-overlay" aria-hidden="true">
    <div v-if="box.width > 0" class="co-sub-frame" :style="frameStyle">
      <div
        v-if="showSafeZone && format === '9:16'"
        class="co-sub-safe-vertical"
        data-testid="drama-subtitle-safe-zone"
      >
        <div class="co-sub-safe-right"><span>平台交互避让区</span></div>
        <div class="co-sub-safe-bottom"><span>短视频底部文案避让区（建议字幕抬高至此线上方）</span></div>
      </div>
      <div
        v-else-if="showSafeZone"
        class="co-sub-safe-horizontal"
        data-testid="drama-subtitle-safe-zone"
      >
        <span>16:9 画面安全区</span>
      </div>

      <div
        v-if="layout"
        class="co-sub-anchor"
        :style="cueAnchorStyle"
        data-testid="drama-subtitle-live-cue"
      >
        <div class="co-sub-line" :style="textBoxStyle">
          <template v-if="layout.words.length">
            <template v-for="(w, wi) in layout.words" :key="wi">
              <span
                class="co-sub-word"
                :class="{ 'is-emphasis': !!w.emphasis }"
                :style="wordStyle(wi, w.emphasis)"
                >{{ w.text.replace(/\n$/, "") }}</span
              ><br v-if="w.text.endsWith('\n')" />
            </template>
          </template>
          <template v-else>{{ layout.text }}</template>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.co-sub-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 4;
  overflow: hidden;
}

.co-sub-frame {
  position: absolute;
  overflow: hidden;
}

.co-sub-anchor {
  position: absolute;
  left: 0;
  right: 0;
  display: flex;
  justify-content: center;
  text-align: center;
}

.co-sub-line {
  display: inline-block;
  max-width: 100%;
  line-height: 1.32;
  white-space: pre-wrap;
  word-break: break-word;
  transition: font-size 80ms linear;
}

.co-sub-word {
  display: inline-block;
  white-space: pre-wrap;
  transform-origin: center bottom;
  transition:
    transform 70ms ease-out,
    color 60ms linear;
}

.co-sub-safe-vertical {
  position: absolute;
  inset: 0;
}

.co-sub-safe-bottom {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 17%;
  border-top: 1px dashed rgba(255, 224, 71, 0.78);
  background: rgba(255, 224, 71, 0.1);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 4px;
  font-size: 11px;
  color: rgba(255, 240, 150, 0.92);
}

.co-sub-safe-right {
  position: absolute;
  top: 42%;
  right: 0;
  bottom: 17%;
  width: 14%;
  border-left: 1px dashed rgba(255, 224, 71, 0.65);
  border-top: 1px dashed rgba(255, 224, 71, 0.65);
  background: rgba(255, 224, 71, 0.08);
  display: flex;
  align-items: center;
  justify-content: center;
  writing-mode: vertical-rl;
  font-size: 10px;
  color: rgba(255, 240, 150, 0.85);
}

.co-sub-safe-horizontal {
  position: absolute;
  inset: 5%;
  border: 1px dashed rgba(255, 224, 71, 0.68);
  display: flex;
  align-items: flex-end;
  justify-content: flex-end;
  padding: 4px 8px;
  font-size: 11px;
  color: rgba(255, 240, 150, 0.88);
}
</style>
