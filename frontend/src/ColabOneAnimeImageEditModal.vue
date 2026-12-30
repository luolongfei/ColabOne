<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  Modal as AModal,
  Slider as ASlider,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowCounterClockwise,
  PhCheck,
  PhCheckCircle,
  PhCopy,
  PhEraser,
  PhEye,
  PhKey,
  PhMagicWand,
  PhPaintBrush,
  PhSpinnerGap,
} from "@phosphor-icons/vue";
import ColabOneBrandIcon from "./ColabOneBrandIcon.vue";
import ColabOneHelpBadge from "./ColabOneHelpBadge.vue";
import { colabOneEditAnimeKeyframe } from "./api";
import { COLABONE_ANIME_EDIT_QUICK_CHIPS } from "./colabOneAnimePromptMixer";
import type { ColabOneBrandIconName } from "./colabOneBrandIcons";
import type { ColabOneAIProvidersState } from "./types";

type EditEngineId = "colab_qwen_edit" | "api_volcengine" | "api_openai";
type EditTargetKind = "character" | "scene" | "prop" | "keyframe" | "endframe";

interface BrushStroke {
  radiusRatio: number;
  points: Array<{ x: number; y: number }>;
}

interface EditVersionItem {
  id: string;
  label: string;
  data_url: string;
  engine?: string;
  masked?: boolean;
}

const props = withDefaults(
  defineProps<{
    open: boolean;
    title?: string;
    sourceImage: string;
    animeStyle?: string;
    aspectRatio?: string;
    precisionMode?: string;
    shotId?: string;
    referenceImages?: string[];
    targetKind?: EditTargetKind;
    initialInstruction?: string;
    allowSaveAsNew?: boolean;
    gpuReady: boolean;
    providers?: ColabOneAIProvidersState | null;
    allowGpuUse?: boolean;
    allowExternalApi?: boolean;
    zIndex?: number;
  }>(),
  {
    title: "定妆照微调与局部改图",
    animeStyle: "jp_cel",
    aspectRatio: "3:4",
    precisionMode: "auto",
    shotId: "cast_view",
    referenceImages: () => [],
    targetKind: "character",
    initialInstruction: "",
    allowSaveAsNew: false,
    providers: null,
    allowGpuUse: true,
    allowExternalApi: true,
    zIndex: 1088,
  },
);

const emit = defineEmits<{
  "update:open": [boolean];
  apply: [dataUrl: string];
  "save-as-new": [dataUrl: string];
  "open-provider-config": [provider?: "openai" | "volcengine"];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
}>();

const selectedEngine = ref<EditEngineId>("colab_qwen_edit");
const instruction = ref("");
const running = ref(false);
const feedback = ref<{ tone: "info" | "success" | "warning" | "error"; text: string } | null>(null);

// Version history & compare state
const versions = ref<EditVersionItem[]>([]);
const activeVersionId = ref("orig");
const comparingOriginal = ref(false);

// Optional brush mask painting state
const brushEnabled = ref(false);
const brushSizePx = ref(34);
const strokes = ref<BrushStroke[]>([]);
const activeStroke = ref<BrushStroke | null>(null);
const imgElRef = ref<HTMLImageElement | null>(null);
const canvasElRef = ref<HTMLCanvasElement | null>(null);
const imgNaturalSize = ref<{ w: number; h: number }>({ w: 0, h: 0 });
let imgResizeObserver: ResizeObserver | null = null;
let openRedrawTimer: ReturnType<typeof setTimeout> | null = null;
let activePointerId: number | null = null;
let editSessionId = 0;

const canUseGpu = computed(() => props.gpuReady && props.allowGpuUse !== false);
const externalApiAllowed = computed(() => props.allowExternalApi !== false);
const volcReady = computed(() => Boolean(props.providers?.volcengine?.image_ready));
const openaiReady = computed(() => Boolean(props.providers?.openai?.image_ready));

const engineOptions = computed(() => {
  const list: Array<{
    id: EditEngineId;
    brand: ColabOneBrandIconName;
    title: string;
    badge: string;
    desc: string;
    ready: boolean;
    isApi: boolean;
  }> = [];
  if (props.allowGpuUse !== false) {
    list.push({
      id: "colab_qwen_edit",
      brand: "qwen",
      title: "Qwen-Edit 2511",
      badge: "云端开源",
      desc: "开源局部改图，支持画笔蒙版自动羽化锁定未涂抹区域",
      ready: canUseGpu.value,
      isApi: false,
    });
  }
  if (externalApiAllowed.value) {
    list.push({
      id: "api_volcengine",
      brand: "volcengine",
      title: "火山方舟 Seedream",
      badge: "零 GPU",
      desc: "官方高速 API，涂抹区域羽化回贴，原图其余部分 100% 锁死",
      ready: volcReady.value,
      isApi: true,
    });
    list.push({
      id: "api_openai",
      brand: "openai",
      title: "OpenAI 官方/兼容",
      badge: "原生蒙版",
      desc: "零 GPU 官方 API，原生透明蒙版精准局部重绘与指令遵循强",
      ready: openaiReady.value,
      isApi: true,
    });
  }
  return list;
});

const quickChips = computed(
  () => COLABONE_ANIME_EDIT_QUICK_CHIPS[props.targetKind] || COLABONE_ANIME_EDIT_QUICK_CHIPS.character,
);

const activeVersion = computed<EditVersionItem | null>(() => {
  return (
    versions.value.find((v) => v.id === activeVersionId.value) ||
    versions.value[0] ||
    null
  );
});

const displayedImageUrl = computed(() => {
  if (comparingOriginal.value && versions.value[0]) {
    return versions.value[0].data_url;
  }
  return activeVersion.value?.data_url || props.sourceImage || "";
});

const hasEditedVersion = computed(() => versions.value.length > 1 && activeVersionId.value !== "orig");

function pickDefaultEngine(): EditEngineId {
  if (canUseGpu.value) return "colab_qwen_edit";
  if (externalApiAllowed.value && volcReady.value) return "api_volcengine";
  if (externalApiAllowed.value && openaiReady.value) return "api_openai";
  return engineOptions.value[0]?.id || "colab_qwen_edit";
}

function redrawMaskCanvas() {
  const canvas = canvasElRef.value;
  const img = imgElRef.value;
  if (!canvas || !img) return;
  // Prefer layout clientWidth/clientHeight so CSS modal zoom-in transforms never shrink backing dimensions.
  const rect = img.getBoundingClientRect();
  const cssW = Math.max(1, Math.round(img.clientWidth || rect.width));
  const cssH = Math.max(1, Math.round(img.clientHeight || rect.height));
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const backingW = Math.max(1, Math.round(cssW * dpr));
  const backingH = Math.max(1, Math.round(cssH * dpr));
  if (canvas.width !== backingW || canvas.height !== backingH) {
    canvas.width = backingW;
    canvas.height = backingH;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);
  if (!brushEnabled.value || comparingOriginal.value) return;

  const allStrokes = activeStroke.value
    ? [...strokes.value, activeStroke.value]
    : strokes.value;
  if (!allStrokes.length) return;

  const minSide = Math.min(cssW, cssH);
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.strokeStyle = "rgba(239, 68, 68, 0.48)";
  ctx.fillStyle = "rgba(239, 68, 68, 0.48)";

  for (const st of allStrokes) {
    const r = Math.max(4, st.radiusRatio * minSide);
    if (st.points.length === 1) {
      ctx.beginPath();
      ctx.arc(st.points[0].x * cssW, st.points[0].y * cssH, r, 0, Math.PI * 2);
      ctx.fill();
    } else if (st.points.length > 1) {
      ctx.lineWidth = r * 2;
      ctx.beginPath();
      ctx.moveTo(st.points[0].x * cssW, st.points[0].y * cssH);
      for (let i = 1; i < st.points.length; i += 1) {
        ctx.lineTo(st.points[i].x * cssW, st.points[i].y * cssH);
      }
      ctx.stroke();
    }
  }
  ctx.restore();
}

function detachImgResizeObserver() {
  if (imgResizeObserver) {
    imgResizeObserver.disconnect();
    imgResizeObserver = null;
  }
}

function attachImgResizeObserver() {
  detachImgResizeObserver();
  const el = imgElRef.value;
  if (!el || typeof ResizeObserver === "undefined") return;
  imgResizeObserver = new ResizeObserver(() => {
    redrawMaskCanvas();
  });
  imgResizeObserver.observe(el);
}

function onPreviewImageLoad() {
  const img = imgElRef.value;
  if (img) {
    imgNaturalSize.value = {
      w: img.naturalWidth || 1024,
      h: img.naturalHeight || 1024,
    };
  }
  attachImgResizeObserver();
  nextTick(redrawMaskCanvas);
}

function getNormalizedPoint(evt: PointerEvent): { x: number; y: number } | null {
  const canvas = canvasElRef.value;
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return null;
  const x = Math.max(0, Math.min(1, (evt.clientX - rect.left) / rect.width));
  const y = Math.max(0, Math.min(1, (evt.clientY - rect.top) / rect.height));
  return { x, y };
}

function releaseActiveCanvasPointer(pointerId: number | null) {
  if (pointerId === null) return;
  const canvas = canvasElRef.value;
  if (!canvas) return;
  try {
    if (canvas.hasPointerCapture?.(pointerId)) {
      canvas.releasePointerCapture(pointerId);
    }
  } catch {
    // Ignore if pointer capture is already released.
  }
}

function onCanvasPointerDown(evt: PointerEvent) {
  if (!brushEnabled.value || running.value || comparingOriginal.value) return;
  if (evt.pointerType === "mouse" && evt.button !== 0) return;
  if (activePointerId !== null) return;
  const canvas = canvasElRef.value;
  const pt = getNormalizedPoint(evt);
  if (!canvas || !pt) return;
  activePointerId = evt.pointerId;
  try {
    canvas.setPointerCapture?.(evt.pointerId);
  } catch {
    // Ignore synthetic events without active pointer capture.
  }
  const img = imgElRef.value;
  const rect = canvas.getBoundingClientRect();
  const cssW = Math.max(1, img?.clientWidth || rect.width);
  const cssH = Math.max(1, img?.clientHeight || rect.height);
  const minSide = Math.max(1, Math.min(cssW, cssH));
  activeStroke.value = {
    radiusRatio: (brushSizePx.value / 2) / minSide,
    points: [pt],
  };
  redrawMaskCanvas();
}

function onCanvasPointerMove(evt: PointerEvent) {
  if (!activeStroke.value || evt.pointerId !== activePointerId) return;
  if (evt.pointerType === "mouse" && (evt.buttons & 1) === 0) {
    onCanvasPointerUp(evt);
    return;
  }
  const pt = getNormalizedPoint(evt);
  if (!pt) return;
  activeStroke.value.points.push(pt);
  redrawMaskCanvas();
}

function onCanvasPointerUp(evt?: PointerEvent) {
  if (evt && activePointerId !== null && evt.pointerId !== activePointerId) {
    return;
  }
  const pid = activePointerId;
  activePointerId = null;
  releaseActiveCanvasPointer(pid);
  if (!activeStroke.value) return;
  strokes.value = [...strokes.value, activeStroke.value];
  activeStroke.value = null;
  redrawMaskCanvas();
}

function undoLastStroke() {
  if (!strokes.value.length) return;
  strokes.value = strokes.value.slice(0, -1);
  redrawMaskCanvas();
}

function clearBrushMask() {
  releaseActiveCanvasPointer(activePointerId);
  activePointerId = null;
  strokes.value = [];
  activeStroke.value = null;
  redrawMaskCanvas();
}

function exportMaskPngDataUrl(): string {
  if (!strokes.value.length) return "";
  const w = Math.max(64, imgNaturalSize.value.w || 1024);
  const h = Math.max(64, imgNaturalSize.value.h || 1024);
  const off = document.createElement("canvas");
  off.width = w;
  off.height = h;
  const ctx = off.getContext("2d");
  if (!ctx) return "";

  // OpenAI & ColabOne mask convention: opaque (alpha=255) = keep unchanged; transparent (alpha=0) = edit region.
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, w, h);
  ctx.globalCompositeOperation = "destination-out";
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.strokeStyle = "#000000";
  ctx.fillStyle = "#000000";

  const minSide = Math.min(w, h);
  for (const st of strokes.value) {
    const r = Math.max(4, st.radiusRatio * minSide);
    if (st.points.length === 1) {
      ctx.beginPath();
      ctx.arc(st.points[0].x * w, st.points[0].y * h, r, 0, Math.PI * 2);
      ctx.fill();
    } else if (st.points.length > 1) {
      ctx.lineWidth = r * 2;
      ctx.beginPath();
      ctx.moveTo(st.points[0].x * w, st.points[0].y * h);
      for (let i = 1; i < st.points.length; i += 1) {
        ctx.lineTo(st.points[i].x * w, st.points[i].y * h);
      }
      ctx.stroke();
    }
  }
  return off.toDataURL("image/png");
}

function applyQuickChip(text: string) {
  if (running.value) return;
  instruction.value = text;
}

async function handleRunEdit() {
  if (running.value) return;
  const src = activeVersion.value?.data_url || props.sourceImage;
  if (!src) {
    feedback.value = { tone: "warning", text: "缺少待微调的原始图片" };
    return;
  }
  const instr = instruction.value.trim();
  if (!instr) {
    feedback.value = { tone: "warning", text: "请先输入微调指令，或点选上方快捷微调胶囊" };
    return;
  }

  const eng = selectedEngine.value;
  if (eng === "api_volcengine" && !volcReady.value) {
    feedback.value = { tone: "warning", text: "请先配置字节火山方舟 Seedream API Key" };
    emit("open-provider-config", "volcengine");
    return;
  }
  if (eng === "api_openai" && !openaiReady.value) {
    feedback.value = { tone: "warning", text: "请先配置 OpenAI 官方/兼容 API Key" };
    emit("open-provider-config", "openai");
    return;
  }
  if (eng === "colab_qwen_edit" && !canUseGpu.value) {
    feedback.value = {
      tone: "warning",
      text: "远端 Colab GPU 未启动，你可以启动 GPU 或切换为「火山方舟 Seedream / OpenAI」零显卡微调",
    };
    return;
  }

  const reqSession = editSessionId;
  running.value = true;
  feedback.value = null;
  try {
    const maskDataUrl = brushEnabled.value ? exportMaskPngDataUrl() : "";
    const res = await colabOneEditAnimeKeyframe({
      shot_id: props.shotId || "anime_view",
      engine: eng,
      anime_style: props.animeStyle || "jp_cel",
      aspect_ratio: props.aspectRatio || "3:4",
      precision_mode: props.precisionMode || "auto",
      source_image: src,
      ...(maskDataUrl ? { mask_image: maskDataUrl } : {}),
      reference_images: (props.referenceImages || []).filter(Boolean).slice(0, 2),
      instruction: instr,
      seed: Math.floor(Math.random() * 900000) + 10000,
    });
    if (reqSession !== editSessionId) return;
    if (!res?.data_url) {
      throw new Error("未收到微调后的图像结果，请重试");
    }
    const nextIdx = versions.value.length;
    const item: EditVersionItem = {
      id: `v_${Date.now()}_${nextIdx}`,
      label: `精修 #${nextIdx}`,
      data_url: res.data_url,
      engine: eng,
      masked: Boolean(maskDataUrl),
    };
    versions.value = [...versions.value, item];
    activeVersionId.value = item.id;
    comparingOriginal.value = false;
    clearBrushMask();
    feedback.value = {
      tone: "success",
      text: maskDataUrl
        ? `局部蒙版精修 #${nextIdx} 已完成（未涂抹区域已锁死），可点击「对比原图」查看差异`
        : `定妆微调 #${nextIdx} 已完成，满意后点击右下角「应用当前版本」`,
    };
  } catch (err) {
    if (reqSession !== editSessionId) return;
    feedback.value = {
      tone: "error",
      text: err instanceof Error ? err.message : "图片微调失败",
    };
  } finally {
    if (reqSession === editSessionId) {
      running.value = false;
    }
  }
}

function handleApplySelected() {
  const url = activeVersion.value?.data_url;
  if (!url) return;
  emit("apply", url);
  emit("update:open", false);
}

function handleSaveAsNew() {
  const url = activeVersion.value?.data_url;
  if (!url) return;
  emit("save-as-new", url);
  emit("update:open", false);
}

function onWindowResize() {
  redrawMaskCanvas();
}

function clearOpenRedrawTimer() {
  if (openRedrawTimer !== null) {
    clearTimeout(openRedrawTimer);
    openRedrawTimer = null;
  }
}

function handleModalOpenUpdate(nextOpen: boolean) {
  if (!nextOpen && running.value) return;
  emit("update:open", nextOpen);
}

watch(
  () => props.open,
  (isOpen) => {
    editSessionId += 1;
    running.value = false;
    clearOpenRedrawTimer();
    releaseActiveCanvasPointer(activePointerId);
    activePointerId = null;
    if (isOpen) {
      selectedEngine.value = pickDefaultEngine();
      instruction.value = props.initialInstruction || "";
      feedback.value = null;
      comparingOriginal.value = false;
      brushEnabled.value = false;
      strokes.value = [];
      activeStroke.value = null;
      imgNaturalSize.value = { w: 0, h: 0 };
      versions.value = props.sourceImage
        ? [{ id: "orig", label: "原图", data_url: props.sourceImage }]
        : [];
      activeVersionId.value = "orig";
      window.addEventListener("resize", onWindowResize);
      nextTick(() => {
        const img = imgElRef.value;
        if (img && img.naturalWidth > 0 && img.naturalHeight > 0) {
          imgNaturalSize.value = { w: img.naturalWidth, h: img.naturalHeight };
        }
        attachImgResizeObserver();
        redrawMaskCanvas();
        // Redraw once Ant Design Vue's modal zoom-in transition settles.
        openRedrawTimer = setTimeout(() => {
          openRedrawTimer = null;
          redrawMaskCanvas();
        }, 280);
      });
    } else {
      window.removeEventListener("resize", onWindowResize);
      detachImgResizeObserver();
    }
  },
  { immediate: true },
);

watch([activeVersionId, comparingOriginal, brushEnabled], () => {
  nextTick(redrawMaskCanvas);
});

onBeforeUnmount(() => {
  clearOpenRedrawTimer();
  releaseActiveCanvasPointer(activePointerId);
  activePointerId = null;
  window.removeEventListener("resize", onWindowResize);
  detachImgResizeObserver();
});
</script>

<template>
  <AModal
    :open="open"
    :width="'min(94vw, 960px)'"
    :centered="true"
    :footer="null"
    :closable="!running"
    :mask-closable="!running"
    :keyboard="!running"
    :z-index="zIndex"
    wrap-class-name="co-anime-edit-studio-wrap"
    @update:open="handleModalOpenUpdate"
  >
    <template #title>
      <div class="co-ae-head">
        <div class="co-ae-head-left">
          <PhMagicWand :size="18" weight="duotone" class="co-ae-head-icon" />
          <span>{{ title }}</span>
          <ColabOneHelpBadge
            title="微调与画笔局部改图"
            content="不涂抹时按你的文字指令微调整张图片；开启「画笔涂抹局部」后，用红笔涂在想改的部位（比如头发、眼睛、手里道具），未涂抹的区域会保持原样不跑偏。"
            tip="小白推荐：先直接点选快捷微调胶囊试试；如果只想改脸部表情或手部，再开启画笔涂抹对应部位即可。"
          />
        </div>
        <AButton
          v-if="externalApiAllowed"
          size="small"
          @click="emit('open-provider-config')"
        >
          <template #icon><PhKey :size="13" /></template>
          配置第三方 API
        </AButton>
      </div>
    </template>

    <div class="co-ae-body">
      <AAlert
        v-if="feedback"
        :type="feedback.tone"
        show-icon
        closable
        :message="feedback.text"
        @close="feedback = null"
      />

      <div class="co-ae-grid">
        <!-- Left Canvas & Version Preview Column -->
        <div class="co-ae-canvas-col">
          <div class="co-ae-brush-bar">
            <AButton
              size="small"
              :type="brushEnabled ? 'primary' : 'default'"
              :disabled="running"
              @click="brushEnabled = !brushEnabled"
            >
              <template #icon><PhPaintBrush :size="13" /></template>
              {{ brushEnabled ? "画笔涂抹中（点此切回全图）" : "画笔涂抹局部（可选）" }}
            </AButton>

            <template v-if="brushEnabled">
              <div class="co-ae-slider-wrap">
                <span>笔刷</span>
                <ASlider
                  v-model:value="brushSizePx"
                  :min="14"
                  :max="72"
                  :step="2"
                  style="width: 90px; margin: 0"
                />
              </div>
              <AButton
                size="small"
                :disabled="!strokes.length || running"
                @click="undoLastStroke"
              >
                <template #icon><PhArrowCounterClockwise :size="12" /></template>
                撤销
              </AButton>
              <AButton
                size="small"
                :disabled="!strokes.length || running"
                @click="clearBrushMask"
              >
                <template #icon><PhEraser :size="12" /></template>
                清空
              </AButton>
            </template>

            <AButton
              v-if="versions.length > 1"
              size="small"
              :type="comparingOriginal ? 'primary' : 'default'"
              ghost
              style="margin-left: auto"
              @click="comparingOriginal = !comparingOriginal"
            >
              <template #icon><PhEye :size="13" /></template>
              {{ comparingOriginal ? "正在看原图" : "对比原图" }}
            </AButton>
          </div>

          <div class="co-ae-stage">
            <div class="co-ae-img-box">
              <img
                ref="imgElRef"
                :src="displayedImageUrl"
                alt="待微调图像"
                class="co-ae-preview-img"
                draggable="false"
                @load="onPreviewImageLoad"
              />
              <canvas
                ref="canvasElRef"
                class="co-ae-mask-canvas"
                :class="{ 'is-painting': brushEnabled && !comparingOriginal }"
                @pointerdown="onCanvasPointerDown"
                @pointermove="onCanvasPointerMove"
                @pointerup="onCanvasPointerUp"
                @pointercancel="onCanvasPointerUp"
                @lostpointercapture="onCanvasPointerUp"
              />
              <span v-if="comparingOriginal" class="co-ae-stage-pill">
                原图对比中
              </span>
              <span
                v-else-if="brushEnabled && strokes.length > 0"
                class="co-ae-stage-pill is-mask"
              >
                已圈选局部区域（{{ strokes.length }} 笔）
              </span>
            </div>
          </div>

          <p class="co-ae-hint">
            {{
              brushEnabled
                ? "在图片上直接涂抹想要修改的部位（红色半透明区）；其余未涂抹部分将自动羽化锁定。"
                : "当前为全图指令微调（保持身份与画风不变）；若只想改局部细节，可点击上方「画笔涂抹局部」。"
            }}
          </p>

          <!-- Version history switcher -->
          <div v-if="versions.length > 1" class="co-ae-versions">
            <span class="co-ae-versions-label">历史版本：</span>
            <button
              v-for="ver in versions"
              :key="ver.id"
              type="button"
              class="co-ae-version-pill"
              :class="{ 'is-active': activeVersionId === ver.id && !comparingOriginal }"
              @click="
                activeVersionId = ver.id;
                comparingOriginal = false;
                clearBrushMask();
              "
            >
              <span>{{ ver.label }}</span>
              <ATag v-if="ver.masked" :bordered="false" color="orange" class="co-ae-mini-tag">
                局部
              </ATag>
            </button>
          </div>
        </div>

        <!-- Right Controls Column -->
        <div class="co-ae-ctrl-col">
          <div class="co-ae-block">
            <div class="co-ae-block-label">
              <span>选择微调引擎</span>
              <ColabOneHelpBadge
                title="局部改图引擎怎么选？"
                :items="[
                  { label: 'Qwen-Edit 2511', desc: '云端 Colab GPU 开源精修，适合连着 GPU 时零 API 费用改图。' },
                  { label: '火山方舟 Seedream', desc: '无需启动 GPU，速度快、2K 高清，配合画笔可锁死未涂抹区域。' },
                  { label: 'OpenAI 官方/兼容', desc: '无需启动 GPU，原生支持透明蒙版精修，听懂复杂自然语言指令。' }
                ]"
              />
            </div>
            <div class="co-ae-engine-list">
              <button
                v-for="eng in engineOptions"
                :key="eng.id"
                type="button"
                class="co-ae-engine-card"
                :class="{ 'is-selected': selectedEngine === eng.id }"
                :disabled="running"
                @click="selectedEngine = eng.id"
              >
                <div class="co-ae-engine-top">
                  <span class="co-ae-engine-name">
                    <ColabOneBrandIcon :name="eng.brand" :size="14" />
                    <span>{{ eng.title }}</span>
                  </span>
                  <ATag :bordered="false" :color="eng.isApi ? 'green' : 'blue'" class="co-ae-mini-tag">
                    {{ eng.badge }}
                  </ATag>
                </div>
                <div class="co-ae-engine-desc">{{ eng.desc }}</div>
                <div
                  class="co-ae-engine-status"
                  :class="eng.ready ? 'is-ready' : 'is-pending'"
                  @click.stop="
                    !eng.ready && eng.isApi
                      ? emit(
                          'open-provider-config',
                          eng.id === 'api_openai' ? 'openai' : 'volcengine',
                        )
                      : (selectedEngine = eng.id)
                  "
                >
                  <PhCheckCircle v-if="eng.ready" :size="12" weight="fill" />
                  <span>
                    {{
                      eng.ready
                        ? "已就绪"
                        : eng.isApi
                          ? "去配置 API Key"
                          : "需先启动云端 GPU"
                    }}
                  </span>
                </div>
              </button>
            </div>
          </div>

          <div class="co-ae-block">
            <div class="co-ae-block-label">
              <span>一键微调灵感（点选自动填入）</span>
            </div>
            <div class="co-ae-chips">
              <button
                v-for="(chip, idx) in quickChips"
                :key="idx"
                type="button"
                class="co-ae-chip"
                :disabled="running"
                @click="applyQuickChip(chip.instruction)"
              >
                {{ chip.label }}
              </button>
            </div>
          </div>

          <div class="co-ae-block">
            <div class="co-ae-block-label">
              <span>微调 / 局部修改指令</span>
            </div>
            <AInput.TextArea
              v-model:value="instruction"
              :rows="4"
              :disabled="running"
              placeholder="用自然语言说明你想调整什么，例如：把头发改成银白色短发、嘴角微微上扬微笑、手里的太刀换成发光法杖..."
            />
          </div>

          <AButton
            type="primary"
            block
            :loading="running"
            @click="handleRunEdit"
          >
            <template #icon>
              <PhSpinnerGap v-if="running" :size="15" class="co-spin" />
              <PhMagicWand v-else :size="15" />
            </template>
            {{
              running
                ? "正在生成微调结果..."
                : brushEnabled && strokes.length > 0
                  ? "按涂抹区域执行局部精修"
                  : "开始智能微调"
            }}
          </AButton>
        </div>
      </div>

      <div class="co-ae-footer">
        <AButton :disabled="running" @click="emit('update:open', false)">取消</AButton>
        <div class="co-ae-footer-right">
          <AButton
            v-if="allowSaveAsNew && hasEditedVersion"
            :disabled="running"
            @click="handleSaveAsNew"
          >
            <template #icon><PhCopy :size="14" /></template>
            另存为新视图
          </AButton>
          <AButton
            type="primary"
            :disabled="running || !hasEditedVersion"
            @click="handleApplySelected"
          >
            <template #icon><PhCheck :size="14" /></template>
            应用当前版本
          </AButton>
        </div>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
.co-ae-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-right: 28px;
}

.co-ae-head-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.co-ae-head-icon {
  color: var(--co-accent);
}

.co-ae-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-ae-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.co-ae-canvas-col {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-ae-brush-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.co-ae-slider-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-ae-stage {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 280px;
  max-height: 54vh;
  padding: 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  overflow: hidden;
}

.co-ae-img-box {
  position: relative;
  display: inline-flex;
  max-width: 100%;
  max-height: 50vh;
  line-height: 0;
}

.co-ae-preview-img {
  display: block;
  max-width: 100%;
  max-height: 50vh;
  object-fit: contain;
  border-radius: 8px;
  user-select: none;
}

.co-ae-mask-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  border-radius: 8px;
  pointer-events: none;
}

.co-ae-mask-canvas.is-painting {
  pointer-events: auto;
  cursor: crosshair;
  touch-action: none;
}

.co-ae-stage-pill {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 3px 9px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.78);
  color: #fff;
  font-size: 11.5px;
  line-height: 1.4;
  pointer-events: none;
}

.co-ae-stage-pill.is-mask {
  background: rgba(220, 38, 38, 0.86);
}

.co-ae-hint {
  margin: 0;
  font-size: 12px;
  color: var(--co-muted);
  line-height: 1.45;
}

.co-ae-versions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ae-versions-label {
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-ae-version-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
}

.co-ae-version-pill.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-ae-ctrl-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.co-ae-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ae-block-label {
  display: inline-flex;
  align-items: center;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ae-engine-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-ae-engine-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.co-ae-engine-card:hover {
  border-color: var(--co-input-border);
  background: var(--co-soft-hover);
}

.co-ae-engine-card.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-ae-engine-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-ae-engine-name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--co-text);
}

.co-ae-engine-desc {
  font-size: 11.5px;
  color: var(--co-secondary-text);
  line-height: 1.4;
}

.co-ae-engine-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
}

.co-ae-engine-status.is-ready {
  color: var(--co-success, #22c55e);
}

.co-ae-engine-status.is-pending {
  color: var(--co-warning, #f59e0b);
}

.co-ae-mini-tag {
  margin-inline-end: 0;
  font-size: 11px;
  line-height: 1.4;
}

.co-ae-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ae-chip {
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease,
    color 0.15s ease;
}

.co-ae-chip:hover {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-ae-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--co-border);
}

.co-ae-footer-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 780px) {
  .co-ae-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 680px), (pointer: coarse) and (max-height: 540px) {
  .co-ae-footer {
    flex-wrap: wrap;
    gap: 6px 8px;
    padding-top: 8px;
  }

  .co-ae-footer-right {
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 6px;
    flex: 1 1 auto;
  }
}
</style>
