<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from "vue";
import {
  PhArrowsClockwise,
  PhCheckCircle,
  PhEye,
  PhFilmSlate,
  PhVideoCamera,
  PhGear,
  PhListBullets,
  PhNotePencil,
  PhPlay,
  PhQuestion,
  PhSparkle,
  PhStop,
  PhX,
} from "@phosphor-icons/vue";
import "./colabOneDramaDirectorPanel.css";

type Verdict = "pass" | "retake" | "uncertain";
type ReportFilter = "all" | Verdict;
type Mode = "plan" | "draft" | "review";

const props = withDefaults(
  defineProps<{
    provider: string;
    messages: { role: "user" | "director"; text: string }[];
    reports: {
      index: number;
      title: string;
      verdict: Verdict;
      reason: string;
      seconds: number;
      issues: string[];
      fix: string;
    }[];
    busy: string;
    canShoot: boolean;
    scoreChoice?: "off" | "auto";
    scoreOutdated: boolean;
    canReview: boolean;
    hasShots: boolean;
    hasCast: boolean;
    previs?: boolean;
    active: boolean;
    open: boolean;
    presentation?: "drawer" | "docked";
  }>(),
  { presentation: "drawer" },
);

const emit = defineEmits<{
  toggle: [];
  stage: [];
  settings: [];
  score: [mode: "off" | "auto"];
  run: [wish: string, mode: Mode, autoRetake: boolean];
  stop: [];
  seek: [index: number, seconds: number];
}>();

const bodyId = useId();
const wish = ref("");
const autoRetake = ref(false);
const authorized = ref(false);
const editor = ref<HTMLTextAreaElement>();
const log = ref<HTMLElement>();
const blocked = computed(() => props.active || !!props.busy);
const ready = computed(() => !!props.provider && !blocked.value);
const canPlan = computed(
  () => ready.value && (!!wish.value.trim() || props.hasShots),
);
const canDraft = computed(() => canPlan.value && props.canShoot);
const canInspect = computed(() => ready.value && props.canReview);
const primary = computed<Mode>(() =>
  canInspect.value
    ? "review"
    : props.hasShots && canDraft.value
      ? "draft"
      : "plan",
);
// Context-aware Ctrl/Cmd + Enter target: reviews draft when reviewing, otherwise plans shots.
const shortcutMode = computed<Mode>(() =>
  primary.value === "review" ? "review" : "plan",
);
const shortcutHint = computed(() =>
  shortcutMode.value === "review" ? "只审当前初剪" : "编排分镜，不拍视频",
);
const placeholder = computed(() => {
  if (props.canReview) return "例如，重点检查第 3 镜的反应速度和道具接戏。";
  if (props.hasShots) return "例如，保留现有台词，警告声一响，三人立刻伏低。";
  if (props.hasCast)
    return "例如，用选好的角色拍一场 30 秒的雨夜追逐，最后揭开误会。";
  return "例如，拍一段 15 秒的雨夜空镜，一把红伞被风卷过街角。";
});
const verdicts = {
  uncertain: "待确认",
  retake: "建议重拍",
  pass: "通过",
} as const;
const filter = ref<ReportFilter>("all");
const counts = computed(() => {
  const totals = { uncertain: 0, retake: 0, pass: 0 };
  for (const item of props.reports) totals[item.verdict]++;
  return totals;
});
const selected = computed<ReportFilter>(() => {
  if (filter.value === "all") return "all";
  if (counts.value[filter.value]) return filter.value;
  return "all";
});
const rows = computed(() =>
  selected.value === "all"
    ? props.reports
    : props.reports.filter((r) => r.verdict === selected.value),
);
const status = computed(() => {
  if (props.busy || props.active) return props.busy || "正在执行";
  if (props.reports.length)
    return (Object.keys(verdicts) as Verdict[])
      .filter((key) => counts.value[key])
      .map((key) => counts.value[key] + " 镜" + verdicts[key])
      .join(" · ");
  if (!props.provider) return "设置 AI 服务后即可开始";
  if (props.canReview) return "初剪已就绪，可指定审片重点";
  return props.hasShots ? "沿用当前分镜，或告诉我想改哪里" : "说说你想拍的故事";
});
const isBodyOpen = computed(
  () => props.presentation === "docked" || props.open,
);
const attentionCount = computed(
  () => counts.value.retake + counts.value.uncertain,
);

const followLog = ref(true);
let backdropPressed = false;

function onLogScroll() {
  const el = log.value;
  if (!el) return;
  followLog.value = el.scrollHeight - el.scrollTop - el.clientHeight <= 48;
}

function onBackdropPointerdown(event: PointerEvent) {
  backdropPressed = event.target === event.currentTarget;
}

function onBackdropClick(event: MouseEvent) {
  const shouldClose = backdropPressed && event.target === event.currentTarget;
  backdropPressed = false;
  if (shouldClose) emit("toggle");
}

watch(
  () =>
    [
      isBodyOpen.value,
      props.messages.length,
      props.messages.at(-1)?.text,
    ] as const,
  async ([opened, count], prev) => {
    if (!opened) return;
    const justOpened = !prev || !prev[0];
    const addedCount = prev ? count - prev[1] : count;
    const lastIsUser = addedCount > 0 && props.messages.at(-1)?.role === "user";
    if (!justOpened && !lastIsUser && !followLog.value) return;
    await nextTick();
    if (log.value) {
      log.value.scrollTop = log.value.scrollHeight;
      followLog.value = true;
    }
  },
  { immediate: true },
);

function run(mode: Mode) {
  const enabled = { plan: canPlan, draft: canDraft, review: canInspect };
  if (!enabled[mode].value) return;
  followLog.value = true;
  authorized.value = mode === "draft" && autoRetake.value;
  emit("run", wish.value.trim(), mode, authorized.value);
  wish.value = "";
  if (mode === "draft") autoRetake.value = false;
  if (mode !== "plan") filter.value = "all";
}

function reuse(text: string) {
  wish.value = text.slice(0, 1500);
  editor.value?.focus();
}

const secondsLabel = (seconds: number) => Math.round(seconds * 100) / 100;

function shortcut(event: KeyboardEvent) {
  if (
    (event.ctrlKey || event.metaKey) &&
    !event.isComposing &&
    event.keyCode !== 229 &&
    (wish.value.trim() || shortcutMode.value === "review")
  ) {
    event.preventDefault();
    run(shortcutMode.value);
  }
}
</script>

<template>
  <section
    class="co-director-panel"
    :class="presentation === 'docked' ? 'is-docked' : 'is-drawer'"
    aria-label="AI 执行导演"
    @focusin.stop
  >
    <header class="co-director-head">
      <button
        type="button"
        class="co-director-toggle"
        :class="{ 'is-open': isBodyOpen, 'is-running': active }"
        :aria-controls="bodyId"
        :aria-expanded="isBodyOpen"
        aria-label="AI 执行导演"
        :title="status"
        @click="presentation === 'drawer' && emit('toggle')"
      >
        <span class="co-director-icon"><PhSparkle weight="fill" /></span>
        <span
          v-if="presentation === 'docked'"
          class="co-director-dock-titles"
        >
          <strong>AI 执行导演</strong>
          <span class="co-director-state" role="status" :title="status">{{
            status
          }}</span>
        </span>
        <strong v-else>AI 执行导演</strong>
        <span
          v-if="presentation === 'drawer' && attentionCount"
          class="co-director-badge"
          >{{ attentionCount }}</span
        >
        <span
          v-else-if="presentation === 'drawer' && reports.length"
          class="co-director-badge is-pass"
          >{{ reports.length }}</span
        >
      </button>
      <button
        v-if="active && (presentation === 'docked' || !open)"
        type="button"
        class="co-btn co-small co-director-stop"
        title="已提交的任务会继续运行"
        @click="emit('stop')"
      >
        <PhStop weight="fill" />停止后续
      </button>
      <button
        v-else-if="presentation === 'docked' || !open"
        type="button"
        class="co-btn co-small co-quiet co-director-settings"
        :class="{ 'is-empty': !provider }"
        :disabled="blocked"
        :title="provider ? '更换 AI 服务 · ' + provider : '设置 AI 服务'"
        aria-label="设置 AI 服务"
        @click="emit('settings')"
      >
        <PhGear /><span v-if="presentation === 'docked' || !provider">{{
          provider || "设置 AI 服务"
        }}</span>
      </button>
    </header>

    <div
      v-if="presentation === 'drawer' && open"
      class="co-director-backdrop"
      @pointerdown="onBackdropPointerdown"
      @click="onBackdropClick"
    >
      <div :id="bodyId" class="co-director-drawer-pane">
        <div class="co-director-drawer-header">
          <div class="co-director-drawer-lead">
            <span class="co-director-icon"><PhSparkle weight="fill" /></span>
            <div class="co-director-drawer-titles">
              <strong>AI 执行导演</strong>
              <span class="co-director-state" role="status" :title="status">{{
                status
              }}</span>
            </div>
          </div>
          <div class="co-director-drawer-actions">
            <button
              v-if="active"
              type="button"
              class="co-btn co-small co-director-stop"
              title="已提交的任务会继续运行"
              @click="emit('stop')"
            >
              <PhStop weight="fill" />停止后续
            </button>
            <button
              v-else
              type="button"
              class="co-btn co-small co-quiet co-director-drawer-settings"
              :disabled="blocked"
              :title="provider ? '更换 AI 服务 · ' + provider : '设置 AI 服务'"
              aria-label="设置 AI 服务"
              @click="emit('settings')"
            >
              <PhGear /><span>{{ provider || "设置 AI 服务" }}</span>
            </button>
            <button
              type="button"
              class="co-btn co-tool"
              aria-label="关闭面板"
              title="关闭面板"
              @click="emit('toggle')"
            >
              <PhX />
            </button>
          </div>
        </div>
        <div v-if="active" class="co-director-running co-hint">
          <span v-if="authorized"
            >本轮仅自动重拍有画面证据的问题镜头，最多一次。</span
          >
          停止后不再执行下一步，已提交的拍摄任务会继续运行。
        </div>
        <div class="co-director-body">
          <div class="co-director-chat">
            <div
              v-if="messages.length"
              ref="log"
              role="log"
              aria-label="导演对话"
              class="co-director-log"
              tabindex="0"
              @scroll="onLogScroll"
            >
              <div
                v-for="(message, index) in messages"
                :key="index"
                class="co-director-message"
                :class="{ 'is-user': message.role === 'user' }"
              >
                <b>{{ message.role === "user" ? "你" : "导演" }}</b>
                <span>{{ message.text }}</span>
                <button
                  v-if="message.role === 'user' && !wish && !blocked"
                  type="button"
                  class="co-director-reuse"
                  @click="reuse(message.text)"
                >
                  再编辑
                </button>
              </div>
            </div>
            <div class="co-director-compose">
              <textarea
                ref="editor"
                v-model="wish"
                aria-label="给执行导演的要求"
                rows="3"
                maxlength="1500"
                :placeholder="placeholder"
                @keydown.enter="shortcut"
              />
              <div class="co-director-guide co-hint">
                <span v-if="wish.trim() || shortcutMode === 'review'"
                  ><span class="co-director-shortcut">Ctrl / ⌘ + Enter </span
                  >{{ shortcutHint }}</span
                >
                <span v-else>{{
                  hasShots ? "留空沿用当前分镜" : "写下故事或要求，角色可选"
                }}</span>
                <span v-if="wish">{{ wish.length }} / 1500</span>
              </div>
            </div>
            <div class="co-director-actions">
              <button
                type="button"
                class="co-btn co-small"
                :class="{ 'co-primary': primary === 'plan' }"
                :disabled="!canPlan"
                title="只编排分镜，不拍视频"
                @click="run('plan')"
              >
                <PhNotePencil />编排分镜
              </button>
              <button
                v-if="previs"
                type="button"
                class="co-btn co-small"
                :disabled="blocked || !!wish.trim()"
                :title="
                  wish.trim()
                    ? '请先清空上方文字再按当前分镜预演'
                    : '检查现有分镜，按需在本机生成白模，不拍摄'
                "
                @click="emit('stage')"
              >
                <PhVideoCamera />分镜预演
              </button>
              <button
                type="button"
                class="co-btn co-small"
                :class="{ 'co-primary': primary === 'draft' }"
                :disabled="!canDraft"
                :title="canShoot ? '拍摄初剪，再逐镜审片' : '拍摄暂不可用'"
                @click="run('draft')"
              >
                <PhFilmSlate />拍初剪并审片
              </button>
              <button
                type="button"
                class="co-btn co-small"
                :class="{ 'co-primary': primary === 'review' }"
                :disabled="!canInspect"
                :title="
                  canReview
                    ? '只分析现有初剪，不拍摄或重拍'
                    : '需要可用的当前初剪'
                "
                @click="run('review')"
              >
                <PhEye />只审当前初剪
              </button>
            </div>
            <p v-if="previs" class="co-hint">
              导演逐镜判断走位和运镜，需白模的镜头会先停下等你确认。
            </p>
            <label
              v-if="canShoot && !active && scoreChoice"
              class="co-director-permission"
            >
              <input
                type="checkbox"
                :checked="scoreChoice === 'auto'"
                :disabled="!ready"
                @change="emit('score', scoreChoice === 'off' ? 'auto' : 'off')"
              />
              <span
                >AI 自动配乐<span class="co-hint">{{
                  scoreChoice === "off"
                    ? "下一版只保留原声。"
                    : scoreOutdated
                      ? "热更新后可配乐，当前只出原声。"
                      : "按情绪配乐，对白时自动压低音乐。"
                }}</span></span
              >
            </label>
            <label v-if="canShoot && !active" class="co-director-permission">
              <input v-model="autoRetake" type="checkbox" :disabled="!ready" />
              <span
                >拍初剪时自动重拍一轮<span class="co-hint"
                  >仅重拍有画面证据的问题镜头，存疑项留给你确认。</span
                ></span
              >
            </label>
            <p v-else-if="ready" class="co-director-note">
              拍摄暂不可用，仍可编排分镜。
            </p>
            <p class="co-director-note">
              审片会将视频抽帧和文字发给{{
                provider || "所选 AI 服务"
              }}。正式版始终由你手动开拍。
            </p>
          </div>
          <section
            v-if="reports.length"
            class="co-director-reports"
            aria-label="逐镜审片"
          >
            <div
              class="co-director-filters"
              role="group"
              aria-label="筛选审片结果"
            >
              <button
                type="button"
                class="co-btn co-small co-quiet"
                :class="{ 'is-chosen': selected === 'all' }"
                :aria-pressed="selected === 'all'"
                @click="filter = 'all'"
              >
                <PhListBullets />全部 {{ reports.length }}
              </button>
              <button
                v-for="(title, key) in verdicts"
                :key="key"
                type="button"
                class="co-btn co-small co-quiet"
                :class="{ 'is-chosen': selected === key }"
                :disabled="!counts[key]"
                :aria-pressed="selected === key"
                @click="filter = key"
              >
                <PhQuestion v-if="key === 'uncertain'" />
                <PhArrowsClockwise v-else-if="key === 'retake'" />
                <PhCheckCircle v-else />{{ title }} {{ counts[key] }}
              </button>
            </div>
            <div :key="selected" class="co-director-list" tabindex="0">
              <article v-for="item in rows" :key="item.index">
                <div class="co-director-slate">
                  <strong
                    >第 {{ item.index + 1 }} 镜<span v-if="item.title">
                      · {{ item.title }}</span
                    ></strong
                  >
                  <button
                    type="button"
                    class="co-btn co-small"
                    :disabled="blocked"
                    :aria-label="
                      '查看第 ' +
                      (item.index + 1) +
                      ' 镜第 ' +
                      secondsLabel(item.seconds) +
                      ' 秒'
                    "
                    @click="emit('seek', item.index, item.seconds)"
                  >
                    <PhPlay weight="fill" />镜内
                    {{ secondsLabel(item.seconds) }} 秒
                  </button>
                </div>
                <b v-if="item.issues.length">{{ item.issues.join("、") }}</b>
                <p>{{ item.reason }}</p>
                <p v-if="item.fix" class="co-director-fix">
                  <b>建议</b>{{ item.fix }}
                </p>
              </article>
            </div>
          </section>
        </div>
      </div>
    </div>

    <template v-else-if="presentation === 'docked'">
      <div v-if="active" class="co-director-running co-hint">
        <span v-if="authorized"
          >本轮仅自动重拍有画面证据的问题镜头，最多一次。</span
        >
        停止后不再执行下一步，已提交的拍摄任务会继续运行。
      </div>
      <div :id="bodyId" class="co-director-body">
        <div class="co-director-chat">
          <div
            v-if="messages.length"
            ref="log"
            role="log"
            aria-label="导演对话"
            class="co-director-log"
            tabindex="0"
            @scroll="onLogScroll"
          >
            <div
              v-for="(message, index) in messages"
              :key="index"
              class="co-director-message"
              :class="{ 'is-user': message.role === 'user' }"
            >
              <b>{{ message.role === "user" ? "你" : "导演" }}</b>
              <span>{{ message.text }}</span>
              <button
                v-if="message.role === 'user' && !wish && !blocked"
                type="button"
                class="co-director-reuse"
                @click="reuse(message.text)"
              >
                再编辑
              </button>
            </div>
          </div>
          <div class="co-director-compose">
            <textarea
              ref="editor"
              v-model="wish"
              aria-label="给执行导演的要求"
              rows="2"
              maxlength="1500"
              :placeholder="placeholder"
              @keydown.enter="shortcut"
            />
            <div class="co-director-guide co-hint">
              <span v-if="wish.trim() || shortcutMode === 'review'"
                ><span class="co-director-shortcut">Ctrl / ⌘ + Enter </span
                >{{ shortcutHint }}</span
              >
              <span v-else>{{
                hasShots ? "留空沿用当前分镜" : "写下故事或要求，角色可选"
              }}</span>
              <span v-if="wish">{{ wish.length }} / 1500</span>
            </div>
          </div>
          <div class="co-director-actions">
            <button
              type="button"
              class="co-btn co-small"
              :class="{ 'co-primary': primary === 'plan' }"
              :disabled="!canPlan"
              title="只编排分镜，不拍视频"
              @click="run('plan')"
            >
              <PhNotePencil />编排分镜
            </button>
            <button
              v-if="previs"
              type="button"
              class="co-btn co-small"
              :disabled="blocked || !!wish.trim()"
              :title="
                wish.trim()
                  ? '请先清空上方文字再按当前分镜预演'
                  : '检查现有分镜，按需在本机生成白模，不拍摄'
              "
              @click="emit('stage')"
            >
              <PhVideoCamera />分镜预演
            </button>
            <button
              type="button"
              class="co-btn co-small"
              :class="{ 'co-primary': primary === 'draft' }"
              :disabled="!canDraft"
              :title="canShoot ? '拍摄初剪，再逐镜审片' : '拍摄暂不可用'"
              @click="run('draft')"
            >
              <PhFilmSlate />拍初剪并审片
            </button>
            <button
              type="button"
              class="co-btn co-small"
              :class="{ 'co-primary': primary === 'review' }"
              :disabled="!canInspect"
              :title="
                canReview
                  ? '只分析现有初剪，不拍摄或重拍'
                  : '需要可用的当前初剪'
              "
              @click="run('review')"
            >
              <PhEye />只审当前初剪
            </button>
          </div>
          <p v-if="previs" class="co-hint">
            导演逐镜判断走位和运镜，需白模的镜头会先停下等你确认。
          </p>
          <label
            v-if="canShoot && !active && scoreChoice"
            class="co-director-permission"
          >
            <input
              type="checkbox"
              :checked="scoreChoice === 'auto'"
              :disabled="!ready"
              @change="emit('score', scoreChoice === 'off' ? 'auto' : 'off')"
            />
            <span
              >AI 自动配乐<span class="co-hint">{{
                scoreChoice === "off"
                  ? "下一版只保留原声。"
                  : scoreOutdated
                    ? "热更新后可配乐，当前只出原声。"
                    : "按情绪配乐，对白时自动压低音乐。"
              }}</span></span
            >
          </label>
          <label v-if="canShoot && !active" class="co-director-permission">
            <input v-model="autoRetake" type="checkbox" :disabled="!ready" />
            <span
              >拍初剪时自动重拍一轮<span class="co-hint"
                >仅重拍有画面证据的问题镜头，存疑项留给你确认。</span
              ></span
            >
          </label>
          <p v-else-if="ready" class="co-director-note">
            拍摄暂不可用，仍可编排分镜。
          </p>
          <p class="co-director-note">
            审片会将视频抽帧和文字发给{{
              provider || "所选 AI 服务"
            }}。正式版始终由你手动开拍。
          </p>
        </div>
        <section
          v-if="reports.length"
          class="co-director-reports"
          aria-label="逐镜审片"
        >
          <div
            class="co-director-filters"
            role="group"
            aria-label="筛选审片结果"
          >
            <button
              type="button"
              class="co-btn co-small co-quiet"
              :class="{ 'is-chosen': selected === 'all' }"
              :aria-pressed="selected === 'all'"
              @click="filter = 'all'"
            >
              全部 {{ reports.length }}
            </button>
            <button
              v-for="(title, key) in verdicts"
              :key="key"
              type="button"
              class="co-btn co-small co-quiet"
              :class="{ 'is-chosen': selected === key }"
              :disabled="!counts[key]"
              :aria-pressed="selected === key"
              @click="filter = key"
            >
              {{ title }} {{ counts[key] }}
            </button>
          </div>
          <div :key="selected" class="co-director-list" tabindex="0">
            <article v-for="item in rows" :key="item.index">
              <div class="co-director-slate">
                <strong
                  >第 {{ item.index + 1 }} 镜<span v-if="item.title">
                    · {{ item.title }}</span
                  ></strong
                >
                <button
                  type="button"
                  class="co-btn co-small"
                  :disabled="blocked"
                  :aria-label="
                    '查看第 ' +
                    (item.index + 1) +
                    ' 镜第 ' +
                    secondsLabel(item.seconds) +
                    ' 秒'
                  "
                  @click="emit('seek', item.index, item.seconds)"
                >
                  <PhPlay weight="fill" />{{ secondsLabel(item.seconds) }}s
                </button>
              </div>
              <b v-if="item.issues.length">{{ item.issues.join("、") }}</b>
              <p>{{ item.reason }}</p>
              <p v-if="item.fix" class="co-director-fix">
                <b>建议</b>{{ item.fix }}
              </p>
            </article>
          </div>
        </section>
      </div>
    </template>
  </section>
</template>
