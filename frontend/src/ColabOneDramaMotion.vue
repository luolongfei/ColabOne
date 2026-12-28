<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  colabOneDramaBeatRange,
  colabOneDramaMotionBeat,
  colabOneDramaMotionIssue,
  colabOneDramaMotionSource,
  colabOneDramaMotionAnchors,
  type ColabOneDramaBeatRange,
} from "./colabOneDramaMotion";
import {
  colabOneDramaOpenMotion,
  colabOneDramaCloseMotion,
} from "./colabOneDramaMotionUpload";
import type {
  ColabOneDramaPlan,
  ColabOneDramaShot,
} from "./colabOneShortDrama";
import ColabOneDramaBeatStrip from "./ColabOneDramaBeatStrip.vue";
import ColabOneDramaMotionInspector from "./ColabOneDramaMotionInspector.vue";
import ColabOneDramaStage from "./ColabOneDramaStage.vue";
import example from "./assets/colabone-handoff.mp4?url";

const props = defineProps<{
  shot: ColabOneDramaShot;
  plan: ColabOneDramaPlan;
  photos: Record<string, string>;
  outdated: boolean;
  native?: boolean;
  ai?: boolean;
}>();
const emit = defineEmits<{
  checkpoint: [];
  inspect: [index: number];
  stage: [mode: import("./colabOneDramaStage").ColabOneStageMode];
  attach: [data: string, name: string];
}>();
const source = computed(() =>
  colabOneDramaMotionSource(props.shot, props.plan),
);
const issue = computed(() => colabOneDramaMotionIssue(props.shot, props.plan));
const video = ref<HTMLVideoElement>();
const picker = ref<HTMLInputElement>();
const pending = ref(false);
const error = ref("");
const inspecting = ref(false);
const position = ref(0);
const duration = ref(0);
const controller = new AbortController();
onBeforeUnmount(() => controller.abort());
const motion = computed(() => props.shot.motion);
watch(
  () => motion.value?.key,
  () => {
    inspecting.value = false;
    duration.value = position.value = 0;
    error.value = "";
  },
);
const beat = computed(() => colabOneDramaMotionBeat(props.shot));
const range = computed(() => colabOneDramaBeatRange(props.shot));
const handoff = computed(() => beat.value?.name === "道具交接");
const possible = computed(
  () => props.shot.seconds >= 2 && props.shot.seconds <= 14,
);
const labels = computed(() =>
  handoff.value ? ["接稳", "松手"] : ["动作开始", "动作结束"],
);
function seek(t: number) {
  inspecting.value = false;
  const clip = video.value;
  if (!clip || !duration.value) return;
  clip.pause();
  clip.currentTime = (t / props.shot.seconds) * duration.value;
}
function ready() {
  const clip = video.value;
  if (!clip || !Number.isFinite(clip.duration)) return;
  duration.value = clip.duration;
  clip.playbackRate = Math.min(
    8,
    Math.max(0.25, clip.duration / props.shot.seconds),
  );
}
watch(() => props.shot.seconds, ready);
function setRange(next?: ColabOneDramaBeatRange) {
  emit("checkpoint");
  if (next) props.shot.beatRange = next;
  else delete props.shot.beatRange;
}
function mark(i: number, event: Event) {
  const input = event.target as HTMLInputElement;
  const [a, b] = range.value!;
  const pct = Math.round((input.valueAsNumber * 100) / props.shot.seconds);
  if (Number.isFinite(pct)) {
    setRange(
      i === 0
        ? [Math.max(10, Math.min(pct, b - 4)), b]
        : [a, Math.min(90, Math.max(a + 4, pct))],
    );
    seek((range.value![i] * props.shot.seconds) / 100);
  }
  input.value = String((range.value![i] * props.shot.seconds) / 100);
}
function enable(on: boolean) {
  const item = motion.value;
  if (!item) return;
  emit("checkpoint");
  item.enabled = on;
  if (on) {
    item.source = source.value;
    item.anchors = colabOneDramaMotionAnchors(props.shot);
  }
}
function remove() {
  emit("checkpoint");
  delete props.shot.motion;
  delete props.shot.stage;
  position.value = duration.value = 0;
  error.value = "";
}
async function load(file?: File) {
  if (pending.value || props.shot.locked) return;
  pending.value = true;
  error.value = "";
  const shot = props.shot;
  try {
    const blob =
      file ??
      (await (await fetch(example, { signal: controller.signal })).blob());
    if (!blob.size || blob.size > 12 * 1024 * 1024)
      throw new Error("请选择 12 MB 以内的白模视频。");
    const mime = file?.name.toLowerCase().endsWith(".webm")
      ? "video/webm"
      : "video/mp4";
    const data = await new Promise<string>((ok, fail) => {
      const reader = new FileReader();
      reader.onload = () => ok(String(reader.result));
      reader.onerror = () => fail(new Error("无法读取白模视频。"));
      reader.readAsDataURL(blob.slice(0, blob.size, mime));
    });
    const check = await colabOneDramaOpenMotion(
      data,
      props.plan.format,
      controller.signal,
    );
    colabOneDramaCloseMotion(check);
    if (props.shot !== shot || shot.locked || controller.signal.aborted) return;
    position.value = duration.value = 0;
    emit("attach", data, file?.name.slice(0, 160) ?? "礼盒交接 · Blender");
  } catch (e) {
    error.value = e instanceof Error ? e.message : "白模读取失败。";
  } finally {
    pending.value = false;
    if (picker.value) picker.value.value = "";
  }
}
</script>

<template>
  <details
    class="co-transition-frames co-motion"
    :open="!!motion || !!shot.stage?.use"
  >
    <summary>
      白模预演与分拍审片<span>{{
        issue
          ? "待确认"
          : motion?.enabled
            ? "已启用参考"
            : motion
              ? "仅本机"
              : beat?.name || "可选"
      }}</span>
    </summary>
    <div class="co-stack">
      <div class="co-row co-gap">
        <button
          class="co-btn co-small"
          :disabled="pending"
          @click="picker?.click()"
        >
          导入白模视频
        </button>
        <input
          ref="picker"
          type="file"
          hidden
          accept="video/mp4,video/webm,.mp4,.webm"
          @change="picker?.files?.[0] && load(picker.files[0])"
        />
        <button
          v-if="plan.format === '9:16' && !motion"
          type="button"
          class="co-btn co-small"
          :disabled="pending"
          @click="load()"
        >
          礼盒交接示例
        </button>
        <button
          v-if="motion"
          class="co-btn co-small co-quiet"
          :disabled="pending"
          @click="remove"
        >
          移除白模
        </button>
      </div>
      <p v-if="!motion && !shot.stage" class="co-hint">
        导入 Blender 导出的 {{ plan.format }} MP4 或 WebM，最长 15 秒，最大 12
        MB。未启用参考时只在本机预演。
      </p>
      <p v-if="error" role="alert" class="co-motion-error">{{ error }}</p>
      <div v-if="motion" class="co-motion-preview">
        <video
          ref="video"
          :key="motion.key"
          :src="photos[motion.key]"
          playsinline
          muted
          controls
          preload="auto"
          aria-label="本镜白模预演"
          @loadedmetadata="ready"
          @play="inspecting = false"
          @timeupdate="
            position =
              duration && video
                ? (video.currentTime / duration) * shot.seconds
                : 0
          "
          @error="error = '白模无法播放，请重新导入。'"
        />
        <div class="co-stack">
          <strong>{{ motion.label }}</strong>
          <span>{{ position.toFixed(2) }} / {{ shot.seconds }} 秒</span>
          <button
            v-if="possible && duration"
            type="button"
            class="co-btn co-small"
            :aria-expanded="inspecting"
            @click="inspecting = !inspecting"
          >
            {{ inspecting ? "收起逐帧检查" : "逐帧检查手部" }}
          </button>
          <label v-if="!motion.generated" class="co-row co-gap">
            <input
              type="checkbox"
              :checked="motion.enabled"
              :disabled="!possible && !motion.enabled"
              @change="enable(!motion.enabled)"
            />
            用作 H3 运动参考
          </label>
          <p v-if="!possible">2 至 14 秒的镜头可启用参考。</p>
          <p v-else-if="issue && !motion.generated">
            {{ issue }}
            <button class="co-btn co-small" @click="enable(true)">
              确认沿用
            </button>
          </p>
          <p v-else-if="motion.generated && issue" class="co-hint">
            {{ issue }}
          </p>
          <p v-else-if="outdated">请热更新远端服务后再提交运动参考。</p>
          <p v-else class="co-hint">
            工程保存原视频，拍摄只上传画面。可用于 Colab 初剪、正式版和超分。
          </p>
        </div>
      </div>
      <ColabOneDramaMotionInspector
        v-if="motion && inspecting && possible && duration && video"
        :key="[motion.key, shot.seconds, plan.format].join('/')"
        :video="video"
        :seconds="shot.seconds"
        :format="plan.format"
        :range="range"
        :anchor="shot.firstFrame ? photos[shot.firstFrame] : undefined"
        :ending="shot.lastFrame ? photos[shot.lastFrame] : undefined"
      />
      <ColabOneDramaStage
        v-if="(native || shot.stage) && (!motion || motion.generated)"
        :native="!!native"
        :ai="!!ai"
        :loaded="duration > 0"
        :shot="shot"
        :plan="plan"
        @checkpoint="emit('checkpoint')"
        @inspect="emit('inspect', $event)"
        @stage="emit('stage', $event)"
      />
      <template v-if="range">
        <div class="co-row co-gap">
          <strong>{{
            motion?.generated ? "审片抽帧" : beat?.name || "分拍审片"
          }}</strong>
          <label v-for="(label, i) in labels" :key="i" class="co-motion-mark">
            {{ label }}
            <input
              type="number"
              :aria-label="label + '秒数'"
              :value="((shot.seconds * range[i]) / 100).toFixed(2)"
              :step="shot.seconds / 100"
              :min="((i === 0 ? 10 : range[0] + 4) * shot.seconds) / 100"
              :max="((i === 0 ? range[1] - 4 : 90) * shot.seconds) / 100"
              @change="mark(i, $event)"
            />
            秒
          </label>
          <button
            v-if="shot.beatRange"
            class="co-btn co-small co-quiet"
            @click="setRange()"
          >
            恢复自动
          </button>
        </div>
      </template>
      <ColabOneDramaBeatStrip
        v-if="motion || range"
        :shot="shot"
        :enabled="!!duration"
        :current-time="duration ? position : undefined"
        @seek="seek"
      />
      <p v-if="beat || range" class="co-hint">
        {{
          handoff
            ? "核对交接前的持有人、共同托住和松手后的归属。"
            : "核对动作前、中、后的连续性。"
        }}
        审片取 9 帧，调整取样时间不会重拍。
      </p>
      <button v-if="!range" class="co-btn co-small" @click="setRange([40, 60])">
        指定审片时段
      </button>
    </div>
  </details>
</template>

<style>
#co-short-drama .co-app .co-motion {
  & > .co-stack {
    margin-top: 10px;
    container-type: inline-size;
  }
  .co-motion-error {
    padding: 8px 12px;
    border-radius: var(--co-radius-sm, 8px);
    background: var(--co-danger-bg);
    border: 1px solid var(--co-danger-border);
    color: var(--co-danger-text);
    font-size: 13px;
  }
  .co-motion-preview {
    display: grid;
    grid-template-columns: minmax(118px, 38%) minmax(0, 1fr);
    gap: 14px;
    align-items: center;
    overflow-wrap: anywhere;
  }
  .co-motion-preview video {
    display: block;
    width: 100%;
    height: auto;
    min-height: 0;
    max-height: 260px;
    object-fit: contain;
    background: var(--co-cinema);
    border-radius: var(--co-radius-sm, 8px);
  }
  .co-motion-preview input[type="checkbox"] {
    width: 16px;
    height: 16px;
    padding: 0;
    flex-shrink: 0;
    accent-color: var(--co-accent);
  }
  .co-motion-mark {
    white-space: nowrap;
    display: flex;
    align-items: center;
    gap: 3px;
    font-variant-numeric: tabular-nums;
  }
  .co-motion-mark input[type="number"] {
    width: 74px;
    flex-shrink: 0;
    padding: 4px;
    text-align: center;
    font-size: 12px;
  }
  @container (max-width:350px) {
    .co-motion-preview {
      grid-template-columns: 1fr;
    }
  }
}
</style>
