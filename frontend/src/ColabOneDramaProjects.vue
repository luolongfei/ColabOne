<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  PhCheckCircle,
  PhClock,
  PhClockCounterClockwise,
  PhDotsThree,
  PhFilmSlate,
  PhFolderOpen,
  PhMagnifyingGlass,
  PhPencilSimple,
  PhPlay,
  PhPlus,
  PhStack,
  PhTrash,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import {
  buildColabOneDramaShelfItems,
  formatColabOneDramaReviewLabel,
  type ColabOneDramaShelfItem,
} from "./colabOneDramaArtifacts";
import { colabOneDramaClock } from "./colabOneDramaProduction";
import {
  colabOneDramaReviewStatusMap,
  setColabOneDramaReviewStatus,
  type ColabOneDramaReviewState,
} from "./colabOneDramaReviewStatus";
import {
  colabOneDramaPhases,
  type ColabOneDramaProject,
} from "./colabOneShortDrama";
import { formatOutputSize } from "./comfyui";
import type { WorkflowOutput } from "./types";

const props = withDefaults(
  defineProps<{
    projects: ColabOneDramaProject[];
    current: string;
    photos: Record<string, string>;
    outputs?: WorkflowOutput[];
  }>(),
  {
    outputs: () => [],
  },
);

const emit = defineEmits<{
  select: [id: string];
  create: [];
  import: [];
  remove: [id: string];
  "play-deliverable": [item: ColabOneDramaShelfItem, outputId?: string];
  "open-intermediates": [item: ColabOneDramaShelfItem];
}>();

const search = ref("");
const reviewFilter = ref<"all" | ColabOneDramaReviewState>("all");
const openMenuId = ref("");

// The shelf only previews existing material. A cast portrait never becomes a shot frame.
function cover(project?: ColabOneDramaProject, wide = false) {
  if (!project) return [];
  const visualShots = project.shots.filter((shot) => shot.kind !== "card");
  for (const shot of visualShots) {
    for (const id of [
      shot.firstFrame,
      shot.image,
      shot.lastFrame,
      project.boards?.shots?.[shot.id]?.image,
    ]) {
      if (id && props.photos[id]) return [props.photos[id]];
    }
  }
  if (project.boards?.sets) {
    for (const entry of Object.values(project.boards.sets)) {
      if (entry?.image && props.photos[entry.image]) {
        return [props.photos[entry.image]];
      }
    }
  }
  for (const shot of project.shots) {
    for (const id of [shot.firstFrame, shot.image, shot.lastFrame]) {
      if (id && props.photos[id]) return [props.photos[id]];
    }
  }
  return project.roles
    .map((role) => props.photos[role.photos[0]])
    .filter(Boolean)
    .slice(0, wide ? 4 : 2);
}

function deliveryStatus(item: ColabOneDramaShelfItem) {
  if (item.cutLabel) {
    const isFinal =
      item.cutLabel.includes("正式") ||
      item.cutLabel.includes("768P") ||
      item.cutLabel.includes("1080P");
    return {
      label: item.cutLabel,
      tone: (isFinal ? "success" : "accent") as "success" | "accent",
    };
  }
  const project = item.project;
  if (!project) return null;
  const ready = project.versions.filter((v) => !!v.output);
  if (ready.some((v) => v.pass === "final"))
    return { label: "已有正式版", tone: "success" as const };
  if (ready.some((v) => v.pass === "draft"))
    return { label: "已有初剪", tone: "accent" as const };
  return null;
}

const shelfItems = computed<ColabOneDramaShelfItem[]>(() =>
  buildColabOneDramaShelfItems(
    props.projects,
    props.outputs || [],
    props.current,
  ),
);

const hasMultiEpisodeSeries = computed(() =>
  shelfItems.value.some((item) => item.episodeNumber !== null),
);

const hasDeliverableCards = computed(() =>
  shelfItems.value.some(
    (item) =>
      item.kind !== "intermediate" && item.deliverableOutputs.length > 0,
  ),
);

function getReviewState(item: ColabOneDramaShelfItem): ColabOneDramaReviewState {
  if (!item.reviewKey) return "pending";
  return colabOneDramaReviewStatusMap.value[item.reviewKey] ?? "pending";
}

function setReviewState(
  item: ColabOneDramaShelfItem,
  state: ColabOneDramaReviewState,
) {
  if (!item.reviewKey) return;
  setColabOneDramaReviewStatus(item.reviewKey, state);
}

interface ShelfCardVM {
  id: string;
  item: ColabOneDramaShelfItem;
  kind: ColabOneDramaShelfItem["kind"];
  recent: boolean;
  fullSpan: boolean;
  projectId: string;
  rawTitle: string;
  title: string;
  seriesTag: string;
  images: string[];
  summary: string;
  badge: { label: string; tone: "success" | "accent" } | null;
  details: string[];
  stage: string;
  hasVideo: boolean;
  subPreview: Array<{ label: string; count: string }>;
  subExtraCount: number;
}

const allCards = computed<ShelfCardVM[]>(() => {
  const ordered = shelfItems.value;
  // Preserve single-project / non-series full-span recent card behavior so
  // single projects feel spacious, while multi-episode series stay strictly
  // ordered Episode 1, 2, 3, 4, 5 in a uniform grid.
  const multiEpSeries = new Set<string>();
  const epCountBySeries = new Map<string, number>();
  for (const item of ordered) {
    if (item.episodeNumber !== null) {
      const k = item.seriesName.toLowerCase();
      epCountBySeries.set(k, (epCountBySeries.get(k) || 0) + 1);
    }
  }
  for (const [k, cnt] of epCountBySeries.entries()) {
    if (cnt >= 2) multiEpSeries.add(k);
  }

  return ordered.map((item) => {
    const project = item.project;
    const isSeriesMulti = multiEpSeries.has(item.seriesName.toLowerCase());
    const fullSpan = item.recent && !isSeriesMulti;

    if (item.kind === "intermediate") {
      const snapCount = item.snapshotProjects?.length || 0;
      const vidCount = item.intermediateOutputCount || 0;
      const buckets = item.intermediateBuckets || [];
      const subPreview: Array<{ label: string; count: string }> = [];
      if (snapCount > 0) {
        subPreview.push({
          label: "历史工程快照与副本",
          count: `${snapCount} 个`,
        });
      }
      for (const b of buckets.slice(0, snapCount > 0 ? 3 : 4)) {
        subPreview.push({
          label: b.title,
          count: `${b.items.length} 条`,
        });
      }
      const totalGroups = buckets.length + (snapCount > 0 ? 1 : 0);
      const subExtraCount = Math.max(0, totalGroups - subPreview.length);
      const details: string[] = [];
      if (totalGroups > 0) details.push(`${totalGroups} 个分组`);
      if (snapCount > 0) details.push(`${snapCount} 个历史工程`);
      if (vidCount > 0) details.push(`${vidCount} 条过程视频`);
      if (item.intermediateTotalSize && item.intermediateTotalSize > 0) {
        details.push(formatOutputSize(item.intermediateTotalSize));
      }
      return {
        id: item.id,
        item,
        kind: "intermediate",
        recent: false,
        fullSpan: false,
        projectId: "",
        rawTitle: item.displayTitle,
        title: item.displayTitle,
        seriesTag: item.seriesName,
        images: [],
        summary:
          "收纳该剧的分批原片、补拍片段与历史工程快照，点击展开二级列表逐项查看。",
        badge: null,
        details,
        stage: "中间产物集合",
        hasVideo: false,
        subPreview,
        subExtraCount,
      };
    }

    const duration = project
      ? project.shots.reduce((sum, shot) => sum + shot.seconds, 0)
      : 0;
    const primaryOut = item.deliverableOutputs[0];
    const details = project
      ? [
          (project.format === "16:9" ? "横屏 " : "竖屏 ") + project.format,
          project.roles.length + " 位角色",
          project.shots.length + " 镜",
          duration ? colabOneDramaClock(duration) : "",
        ].filter(Boolean)
      : [
          primaryOut ? formatOutputSize(primaryOut.size) : "",
          item.versionCuts && item.versionCuts.length > 1
            ? `${item.versionCuts.length} 个清晰度版本`
            : "",
        ].filter(Boolean);

    const stage = project
      ? (colabOneDramaPhases.find((phase) => phase.id === project.step)
          ?.name || colabOneDramaPhases[0].name) +
        (project.step === 1 && project.shots[project.index]
          ? " · 第 " + (project.index + 1) + " 镜"
          : "")
      : item.kind === "compilation"
        ? "全剧连播成果"
        : "已出片成果";

    const rawTitle = project ? project.title.trim() || "未命名短剧" : item.displayTitle;
    const title =
      item.episodeNumber !== null || item.kind === "compilation"
        ? item.displayTitle
        : rawTitle;
    const seriesTag =
      item.episodeNumber !== null || item.kind === "compilation"
        ? item.seriesName
        : "";

    return {
      id: item.id,
      item,
      kind: item.kind,
      recent: item.recent,
      fullSpan,
      projectId: project?.id || "",
      rawTitle,
      title,
      seriesTag,
      images: cover(project, fullSpan),
      summary: project
        ? project.story.trim().slice(0, 120) ||
          project.roles.map((r) => r.name).join("、")
        : primaryOut?.filename || "",
      badge: deliveryStatus(item),
      details,
      stage,
      hasVideo: item.deliverableOutputs.length > 0,
      subPreview: [],
      subExtraCount: 0,
    };
  });
});

const cards = computed(() => {
  const q = search.value.trim().toLowerCase();
  return allCards.value.filter((card) => {
    if (reviewFilter.value !== "all") {
      if (card.kind === "intermediate") return false;
      if (getReviewState(card.item) !== reviewFilter.value) return false;
    }
    if (!q) return true;
    const haystack = [
      card.title,
      card.rawTitle,
      card.seriesTag,
      card.summary,
      ...card.subPreview.map((s) => s.label),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
});

watch(
  () => props.projects.map((p) => p.id).join(","),
  () => {
    if (
      openMenuId.value &&
      !props.projects.some((p) => p.id === openMenuId.value)
    ) {
      openMenuId.value = "";
    }
  },
);

function toggleMenu(id: string) {
  openMenuId.value = openMenuId.value === id ? "" : id;
}

function handleCardPrimaryClick(card: ShelfCardVM) {
  if (card.kind === "intermediate") {
    emit("open-intermediates", card.item);
    return;
  }
  if (card.projectId) {
    emit("select", card.projectId);
    return;
  }
  if (card.hasVideo) {
    emit("play-deliverable", card.item);
  }
}

function onDocClick(event: MouseEvent) {
  if (!openMenuId.value) return;
  if (document.querySelector("dialog[open]")) return;
  if (
    event
      .composedPath()
      .some(
        (node) =>
          node instanceof HTMLElement &&
          node.matches(".co-project-menu-wrap, dialog"),
      )
  )
    return;
  openMenuId.value = "";
}

function onDocKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key !== "Escape" || !openMenuId.value) return;
  if (document.querySelector("dialog[open]")) return;
  event.stopPropagation();
  event.preventDefault();
  openMenuId.value = "";
}

onMounted(() => {
  document.addEventListener("click", onDocClick);
  window.addEventListener("keydown", onDocKeydown, true);
});
onBeforeUnmount(() => {
  document.removeEventListener("click", onDocClick);
  window.removeEventListener("keydown", onDocKeydown, true);
});
</script>

<template>
  <section class="co-project-shelf" aria-label="我的工程">
    <header class="co-row co-between co-hero">
      <div class="co-row co-gap co-project-heading">
        <h2>我的工程</h2>
        <span v-if="allCards.length" class="co-project-count">{{
          allCards.length
        }}</span>
      </div>
      <div v-if="allCards.length" class="co-row co-gap">
        <div
          v-if="hasDeliverableCards || hasMultiEpisodeSeries"
          class="co-project-review-filter"
          role="group"
          aria-label="按审片状态筛选"
        >
          <button
            v-for="tab in [
              { id: 'all', label: '全部' },
              { id: 'pending', label: '待审' },
              { id: 'approved', label: '已通过' },
              { id: 'needs_revision', label: '需修改' },
            ] as const"
            :key="tab.id"
            type="button"
            class="co-project-filter-pill"
            :class="{ 'is-active': reviewFilter === tab.id }"
            :aria-pressed="reviewFilter === tab.id"
            @click="reviewFilter = tab.id"
          >
            {{ tab.label }}
          </button>
        </div>
        <label v-if="allCards.length > 2" class="co-project-search">
          <PhMagnifyingGlass :size="14" aria-hidden="true" />
          <input
            v-model="search"
            type="search"
            aria-label="搜索工程"
            placeholder="搜索片名或简介"
          />
        </label>
        <button type="button" class="co-btn" @click="emit('import')">
          <PhFolderOpen />打开工程
        </button>
        <button type="button" class="co-btn co-primary" @click="emit('create')">
          <PhPlus />新建工程
        </button>
      </div>
    </header>
    <div v-if="!allCards.length" class="co-project-start">
      <span class="co-project-start-icon" aria-hidden="true">
        <PhFilmSlate weight="duotone" :size="36" />
      </span>
      <h3>开始第一部短剧</h3>
      <p>新建工程开始选角，或打开本机的短剧工程文件。</p>
      <div class="co-row co-gap co-project-start-actions">
        <button type="button" class="co-btn" @click="emit('import')">
          <PhFolderOpen />打开工程
        </button>
        <button type="button" class="co-btn co-primary" @click="emit('create')">
          <PhPlus />新建工程
        </button>
      </div>
    </div>
    <div v-else-if="!cards.length" class="co-empty">
      <p>没有匹配的工程</p>
      <button
        type="button"
        class="co-btn co-small"
        @click="
          search = '';
          reviewFilter = 'all';
        "
      >
        显示全部工程
      </button>
    </div>
    <div v-else class="co-project-list">
      <div
        v-for="card in cards"
        :key="card.id"
        class="co-project-item"
        :class="{
          'is-recent': card.fullSpan,
          'is-intermediate': card.kind === 'intermediate',
          'is-compilation': card.kind === 'compilation',
          'has-open-menu': card.projectId && openMenuId === card.projectId,
        }"
      >
        <button
          type="button"
          class="co-project-card"
          :class="{
            'is-recent': card.recent,
            'is-full-span': card.fullSpan,
            'is-intermediate': card.kind === 'intermediate',
          }"
          :data-testid="
            card.kind === 'intermediate'
              ? 'drama-shelf-intermediate-card'
              : card.kind === 'compilation'
                ? 'drama-shelf-compilation-card'
                : 'drama-shelf-deliverable-card'
          "
          @click="handleCardPrimaryClick(card)"
        >
          <!-- Intermediate Collection Card Cover: Structured 2-level preview -->
          <span
            v-if="card.kind === 'intermediate'"
            class="co-project-cover co-project-inter-cover"
            aria-hidden="true"
          >
            <span class="co-project-inter-head">
              <PhStack :size="15" weight="duotone" />
              <span>二级分组列表</span>
            </span>
            <ul class="co-project-inter-list">
              <li v-for="(sub, idx) in card.subPreview" :key="idx">
                <span class="co-project-inter-name">{{ sub.label }}</span>
                <span class="co-project-inter-cnt">{{ sub.count }}</span>
              </li>
              <li v-if="card.subExtraCount > 0" class="is-more">
                + 其余 {{ card.subExtraCount }} 个分组
              </li>
            </ul>
          </span>

          <!-- Standard Episode / Compilation Cover -->
          <span v-else class="co-project-cover" aria-hidden="true">
            <span v-if="card.images.length" class="co-project-photos">
              <img
                v-for="(photo, i) in card.images"
                :key="i"
                :src="photo"
                alt=""
                loading="lazy"
                decoding="async"
              />
            </span>
            <PhFilmSlate v-else weight="duotone" />
            <span
              v-if="card.hasVideo"
              class="co-project-play-badge"
              title="已有可播放成片"
            >
              <PhPlay :size="12" weight="fill" />成片就绪
            </span>
          </span>

          <span class="co-project-info">
            <span class="co-project-badges">
              <span v-if="card.seriesTag" class="co-project-series-pill">
                《{{ card.seriesTag }}》
              </span>
              <span
                v-if="card.kind === 'compilation'"
                class="co-project-delivery is-comp"
              >
                全剧合集
              </span>
              <span
                v-else-if="card.kind === 'intermediate'"
                class="co-project-delivery is-inter"
              >
                中间产物集合
              </span>
              <span v-if="card.recent" class="co-project-recent">
                <PhClockCounterClockwise :size="15" />上次打开
              </span>
              <span
                v-if="card.badge"
                class="co-project-delivery"
                :class="'is-' + card.badge.tone"
              >
                {{ card.badge.label }}
              </span>
            </span>

            <strong class="co-project-name" :title="card.title">{{
              card.title
            }}</strong>

            <span v-if="card.details.length" class="co-meta"
              ><span v-for="detail in card.details" :key="detail">{{
                detail
              }}</span></span
            >

            <span v-if="card.summary" class="co-project-summary">{{
              card.summary
            }}</span>

            <span class="co-project-status">
              <span>{{ card.stage }}</span>
              <span
                v-if="card.kind === 'intermediate'"
                class="co-project-continue"
              >
                <PhStack :size="13" />展开二级列表
              </span>
              <span
                v-else-if="card.recent && !card.hasVideo"
                class="co-project-continue"
              >
                <PhPencilSimple />继续创作
              </span>
            </span>
          </span>
        </button>

        <!-- Direct Action + Review Status Footer Bar for Deliverable Cards -->
        <div
          v-if="
            card.kind !== 'intermediate' &&
            (card.hasVideo || card.item.episodeNumber !== null)
          "
          class="co-project-deliverable-bar"
          @click.stop
        >
          <div
            class="co-project-review-pills"
            role="group"
            :aria-label="card.title + ' 审片状态'"
          >
            <button
              v-for="st in ['pending', 'approved', 'needs_revision'] as const"
              :key="st"
              type="button"
              class="co-project-review-pill"
              :class="[
                'is-' + st,
                { 'is-active': getReviewState(card.item) === st },
              ]"
              :aria-pressed="getReviewState(card.item) === st"
              :data-testid="'drama-shelf-review-' + st"
              @click="setReviewState(card.item, st)"
            >
              <PhCheckCircle v-if="st === 'approved'" :size="12" />
              <PhWarningCircle v-else-if="st === 'needs_revision'" :size="12" />
              <PhClock v-else :size="12" />
              <span>{{ formatColabOneDramaReviewLabel(st) }}</span>
            </button>
          </div>

          <div class="co-project-deliverable-actions">
            <button
              v-if="card.hasVideo"
              type="button"
              class="co-btn co-small co-primary co-project-play-btn"
              data-testid="drama-shelf-play-btn"
              @click="emit('play-deliverable', card.item)"
            >
              <PhPlay :size="13" weight="fill" />播放成片
            </button>
            <button
              v-if="card.projectId"
              type="button"
              class="co-btn co-small co-quiet"
              @click="emit('select', card.projectId)"
            >
              <PhPencilSimple :size="13" />编辑工程
            </button>
          </div>
        </div>

        <div v-if="card.projectId" class="co-project-menu-wrap">
          <button
            type="button"
            class="co-btn co-tool co-project-more"
            :aria-label="'更多操作：《' + card.rawTitle + '》'"
            title="更多操作"
            aria-haspopup="menu"
            :aria-expanded="openMenuId === card.projectId"
            @click.stop="toggleMenu(card.projectId)"
          >
            <PhDotsThree weight="bold" :size="18" />
          </button>
          <div
            v-if="openMenuId === card.projectId"
            class="co-project-menu"
            role="group"
            :aria-label="'《' + card.rawTitle + '》更多操作'"
          >
            <button
              v-if="card.hasVideo"
              type="button"
              class="co-btn co-small co-quiet co-project-menu-item"
              @click="
                openMenuId = '';
                emit('play-deliverable', card.item);
              "
            >
              <PhPlay :size="15" weight="fill" />播放成片
            </button>
            <button
              type="button"
              class="co-btn co-small co-quiet co-project-menu-item"
              @click="
                openMenuId = '';
                emit('select', card.projectId);
              "
            >
              <PhPencilSimple :size="15" />打开工程
            </button>
            <button
              type="button"
              class="co-btn co-small co-quiet co-project-menu-item co-project-delete"
              :aria-label="'删除工程《' + card.rawTitle + '》'"
              aria-haspopup="dialog"
              @click="emit('remove', card.projectId)"
            >
              <PhTrash :size="15" />删除工程
            </button>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.co-project-shelf {
  padding-block: clamp(2px, 1cqi, 12px);
}
.co-project-heading {
  align-items: center;
}
.co-project-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 22px;
  padding: 0 7px;
  border-radius: var(--co-radius-pill, 9999px);
  background: var(--co-track);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-muted);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.co-project-review-filter {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
  padding: 3px;
  border-radius: var(--co-radius-pill, 9999px);
  background: var(--co-subpill-track, var(--co-track));
  border: 1px solid var(--co-border-secondary);
}
#co-short-drama .co-app .co-project-filter-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px 12px;
  min-height: 28px;
  border: 1px solid transparent;
  border-radius: var(--co-radius-pill, 9999px);
  background: transparent;
  color: var(--co-secondary-text);
  font-size: 12.5px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    color 0.14s ease,
    border-color 0.14s ease;
}
#co-short-drama .co-app .co-project-filter-pill:hover {
  color: var(--co-text);
}
#co-short-drama .co-app .co-project-filter-pill.is-active {
  background: var(--co-subpill-active-bg, var(--co-elevated));
  border-color: var(--co-subpill-active-border, var(--co-border));
  color: var(--co-subpill-active-text, var(--co-text));
  font-weight: 600;
  box-shadow: var(--co-subpill-active-shadow, none);
}
.co-project-search {
  position: relative;
  display: inline-flex;
  align-items: center;
  width: 200px;
  max-width: 100%;
}
.co-project-search > svg {
  position: absolute;
  left: 11px;
  color: var(--co-muted);
  pointer-events: none;
  z-index: 1;
}
.co-project-search > input {
  padding-left: 32px !important;
  font-size: 13px;
  min-height: 34px;
}
.co-project-start {
  margin-top: 8px;
  padding: clamp(36px, 8vh, 64px) 24px;
  border: 1px dashed var(--co-border);
  border-radius: var(--co-radius-lg, 16px);
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 10px;
}
.co-project-start-icon {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  margin-bottom: 4px;
  border-radius: 16px;
  background: var(--co-selected);
  border: 1px solid color-mix(in srgb, var(--co-accent) 24%, transparent);
  color: var(--co-accent);
}
.co-project-start-actions {
  margin-top: 10px;
  justify-content: center;
}
.co-project-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.co-project-item {
  position: relative;
  display: flex;
  flex-direction: column;
  border: 1px solid var(--co-border-secondary);
  border-radius: var(--co-radius-lg, 16px);
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  overflow: visible;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    transform 0.16s ease;
}
.co-project-item:hover {
  border-color: color-mix(in srgb, var(--co-accent) 44%, var(--co-border));
  box-shadow: var(--co-card-shadow-hover);
  transform: translateY(-1px);
}
.co-project-item.has-open-menu {
  z-index: 8;
}
.co-project-item.is-recent {
  grid-column: 1 / -1;
  border-color: color-mix(in srgb, var(--co-accent) 26%, var(--co-border));
}
.co-project-item.is-intermediate {
  border-style: dashed;
}
.co-project-menu-wrap {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 3;
}
#co-short-drama .co-app .co-project-more {
  width: 32px;
  min-height: 32px;
  border-radius: var(--co-radius-sm, 8px);
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-secondary-text);
}
@media (pointer: coarse) {
  #co-short-drama .co-app .co-project-more {
    width: 40px;
    min-height: 40px;
  }
}
.co-project-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  width: max-content;
  min-width: 136px;
  padding: 5px;
  border-radius: var(--co-radius-md, 12px);
  background: var(--co-elevated);
  border: 1px solid var(--co-border);
  box-shadow: var(--co-toast-shadow);
  display: grid;
  gap: 2px;
  z-index: 12;
}
.co-project-menu-item {
  justify-content: flex-start;
  width: 100%;
  padding: 6px 10px;
  min-height: 32px;
  font-size: 13px;
  white-space: nowrap;
  overflow-wrap: normal;
  border-radius: var(--co-radius-sm, 8px);
}
.co-project-menu-item.co-project-delete {
  color: var(--co-danger-text);
}
.co-project-info > .co-project-badges,
.co-project-info > .co-project-name {
  max-width: calc(100% - 46px);
}
#co-short-drama .co-project-card {
  display: grid;
  grid-template-columns: 35% minmax(0, 1fr);
  flex: 1;
  border: 0;
  border-radius: var(--co-radius-lg, 16px);
  overflow: hidden;
  background: transparent;
  box-shadow: none;
  text-align: left;
}
#co-short-drama .co-project-card.is-full-span {
  grid-template-columns: 42% minmax(0, 1fr);
}
.co-project-cover {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 144px;
  font-size: 38px;
  color: var(--co-accent);
  background:
    radial-gradient(
      ellipse at 36% 14%,
      color-mix(in srgb, var(--co-accent) 18%, transparent),
      transparent 64%
    ),
    linear-gradient(155deg, var(--co-elevated), var(--co-subtle));
  border-right: 1px solid var(--co-border-secondary);
}
.is-full-span .co-project-cover {
  min-height: clamp(196px, 23cqi, 244px);
  font-size: 56px;
}
.co-project-inter-cover {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  justify-content: flex-start;
  gap: 6px;
  padding: 12px;
  font-size: 12px;
  color: var(--co-text);
}
.co-project-inter-head {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--co-accent);
}
.co-project-inter-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.co-project-inter-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 3px 6px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--co-surface) 82%, transparent);
  border: 1px solid var(--co-border-secondary);
  font-size: 11px;
}
.co-project-inter-list li.is-more {
  justify-content: center;
  background: transparent;
  border-style: dashed;
  color: var(--co-muted);
}
.co-project-inter-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.co-project-inter-cnt {
  flex: 0 0 auto;
  color: var(--co-muted);
  font-variant-numeric: tabular-nums;
}
.co-project-photos {
  position: absolute;
  inset: 0;
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 2px;
  background: var(--co-cinema);
}
.co-project-photos img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 26%;
}
.co-project-play-badge {
  position: absolute;
  left: 8px;
  bottom: 8px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: var(--co-radius-pill, 9999px);
  background: rgba(15, 23, 42, 0.82);
  border: 1px solid rgba(59, 130, 246, 0.45);
  color: #fff;
  font-size: 11px;
  font-weight: 500;
}
.co-project-info {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  padding: 16px 18px;
}
.co-project-badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.co-project-badges:empty {
  display: none;
}
.co-project-series-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--co-radius-pill, 9999px);
  background: var(--co-track);
  border: 1px solid var(--co-border-secondary);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  font-weight: 500;
}
.co-project-delivery {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--co-radius-pill, 9999px);
  font-size: 11.5px;
  font-weight: 500;
}
.co-project-delivery.is-success {
  background: var(--co-success-bg);
  border: 1px solid var(--co-success-border);
  color: var(--co-success-text);
}
.co-project-delivery.is-accent {
  background: var(--co-selected);
  border: 1px solid color-mix(in srgb, var(--co-accent) 24%, transparent);
  color: var(--co-accent-strong);
}
.co-project-delivery.is-comp {
  background: var(--co-selected);
  border: 1px solid color-mix(in srgb, var(--co-accent) 34%, transparent);
  color: var(--co-accent-strong);
}
.co-project-delivery.is-inter {
  background: var(--co-track);
  border: 1px solid var(--co-border);
  color: var(--co-secondary-text);
}
.co-project-info .co-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  font-variant-numeric: tabular-nums;
}
.co-project-info .co-meta > span {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--co-track);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  line-height: 1.45;
}
.is-full-span .co-project-info {
  padding: clamp(18px, 2.6cqi, 26px);
  gap: 10px;
}
.co-project-name,
.co-project-summary {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font-size: 15.5px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--co-text);
}
.is-full-span .co-project-name {
  font-size: clamp(18px, 2cqi, 22px);
  letter-spacing: -0.015em;
}
.co-project-summary {
  color: var(--co-secondary-text);
  font-size: 13px;
  font-weight: 400;
  line-height: 1.6;
}
.co-project-recent {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: var(--co-radius-pill, 9999px);
  background: var(--co-selected);
  border: 1px solid color-mix(in srgb, var(--co-accent) 24%, transparent);
  color: var(--co-accent-strong);
  font-size: 12px;
  font-weight: 500;
}
.co-project-continue {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: var(--co-radius-pill, 9999px);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-size: 12.5px;
  font-weight: 500;
}
.co-project-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--co-border-secondary);
  width: 100%;
  font-size: 12.5px;
  color: var(--co-muted);
}
.co-project-deliverable-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 14px;
  border-top: 1px solid var(--co-border-secondary);
  background: color-mix(in srgb, var(--co-elevated) 55%, transparent);
  border-radius: 0 0 var(--co-radius-lg, 16px) var(--co-radius-lg, 16px);
}
.co-project-review-pills {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
#co-short-drama .co-app .co-project-review-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  min-height: 28px;
  border-radius: var(--co-radius-pill, 9999px);
  border: 1px solid var(--co-border-secondary);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: all 0.14s ease;
}
#co-short-drama .co-app .co-project-review-pill:hover {
  border-color: color-mix(in srgb, var(--co-accent) 45%, var(--co-border));
  color: var(--co-text);
}
#co-short-drama .co-app .co-project-review-pill.is-pending.is-active {
  background: var(--co-track);
  border-color: var(--co-border);
  color: var(--co-text);
  font-weight: 600;
}
#co-short-drama .co-app .co-project-review-pill.is-approved.is-active {
  background: var(--co-success-bg);
  border-color: var(--co-success-border);
  color: var(--co-success-text);
  font-weight: 600;
}
#co-short-drama .co-app .co-project-review-pill.is-needs_revision.is-active {
  background: var(--co-warning-bg);
  border-color: var(--co-warning-border);
  color: var(--co-warning-text);
  font-weight: 600;
}
.co-project-deliverable-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.co-project-play-btn {
  gap: 4px;
}
@container (max-width: 840px) {
  .co-project-list {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
}
@container (max-width: 560px) {
  .co-project-item {
    --co-project-cover-height: 148px;
  }
  .co-project-item.is-recent {
    --co-project-cover-height: clamp(148px, 46cqi, 216px);
  }
  #co-short-drama .co-project-card,
  #co-short-drama .co-project-card.is-full-span {
    grid-template-columns: minmax(0, 1fr);
  }
  .co-project-cover,
  .is-full-span .co-project-cover {
    min-height: var(--co-project-cover-height);
    border-right: 0;
    border-bottom: 1px solid var(--co-border-secondary);
  }
  .co-project-item .co-project-menu-wrap {
    top: calc(var(--co-project-cover-height) + 10px);
  }
  .co-project-info {
    padding: 14px;
  }
}
</style>
