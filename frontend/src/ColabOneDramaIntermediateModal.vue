<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Button as AButton,
  Input as AInput,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhCaretDown,
  PhCaretRight,
  PhDownloadSimple,
  PhFilmSlate,
  PhFolderOpen,
  PhMagnifyingGlass,
  PhPencilSimple,
  PhPlay,
  PhStack,
  PhTrash,
  PhVideoCamera,
} from "@phosphor-icons/vue";
import type { ColabOneDramaIntermediateBucket } from "./colabOneDramaArtifacts";
import type { ColabOneDramaProject } from "./colabOneShortDrama";
import { formatOutputSize } from "./comfyui";
import type { WorkflowOutput } from "./types";

defineOptions({
  name: "ColabOneDramaIntermediateModal",
});

const props = withDefaults(
  defineProps<{
    open: boolean;
    seriesName: string;
    subGroups: ColabOneDramaIntermediateBucket[];
    snapshotProjects?: ColabOneDramaProject[];
    allowDownload?: boolean;
    allowDeleteOutput?: boolean;
    allowDeleteProject?: boolean;
    deletingOutputIds?: Record<string, boolean>;
    downloadingOutputIds?: Record<string, boolean>;
  }>(),
  {
    snapshotProjects: () => [],
    allowDownload: true,
    allowDeleteOutput: false,
    allowDeleteProject: false,
    deletingOutputIds: () => ({}),
    downloadingOutputIds: () => ({}),
  },
);

const emit = defineEmits<{
  close: [];
  "play-output": [item: WorkflowOutput, bucket: ColabOneDramaIntermediateBucket];
  "download-output": [item: WorkflowOutput];
  "delete-output": [item: WorkflowOutput];
  "open-project": [projectId: string];
  "delete-project": [projectId: string];
}>();

const search = ref("");
const expandedIds = ref<Record<string, boolean>>({});

const SNAPSHOT_GROUP_ID = "__project_snapshots__";

const filteredSnapshots = computed(() => {
  const q = search.value.trim().toLowerCase();
  const list = props.snapshotProjects || [];
  if (!q) return list;
  return list.filter(
    (proj) =>
      proj.title.toLowerCase().includes(q) ||
      proj.id.toLowerCase().includes(q) ||
      proj.story.toLowerCase().includes(q),
  );
});

const filteredBuckets = computed<ColabOneDramaIntermediateBucket[]>(() => {
  const q = search.value.trim().toLowerCase();
  const list = props.subGroups || [];
  if (!q) return list;
  const result: ColabOneDramaIntermediateBucket[] = [];
  for (const bucket of list) {
    const titleMatch =
      bucket.title.toLowerCase().includes(q) ||
      bucket.stageLabel.toLowerCase().includes(q);
    const items = titleMatch
      ? bucket.items
      : bucket.items.filter(
          (item) =>
            item.filename.toLowerCase().includes(q) ||
            (item.gpu_name || "").toLowerCase().includes(q) ||
            (item.drama_stage_label || "").toLowerCase().includes(q),
        );
    if (items.length > 0) {
      result.push({
        ...bucket,
        items,
        totalSize: items.reduce(
          (sum, it) =>
            sum + (typeof it.size === "number" && it.size > 0 ? it.size : 0),
          0,
        ),
      });
    }
  }
  return result;
});

const totalVideoCount = computed(() =>
  (props.subGroups || []).reduce((sum, g) => sum + g.items.length, 0),
);

const totalVideoSize = computed(() =>
  (props.subGroups || []).reduce((sum, g) => sum + (g.totalSize || 0), 0),
);

const totalGroupCount = computed(
  () =>
    (props.subGroups?.length || 0) +
    ((props.snapshotProjects?.length || 0) > 0 ? 1 : 0),
);

const allGroupIds = computed(() => {
  const ids: string[] = [];
  if (filteredSnapshots.value.length > 0) ids.push(SNAPSHOT_GROUP_ID);
  for (const b of filteredBuckets.value) ids.push(b.id);
  return ids;
});

const allExpanded = computed(
  () =>
    allGroupIds.value.length > 0 &&
    allGroupIds.value.every((id) => Boolean(expandedIds.value[id])),
);

watch(
  [() => props.open, () => props.seriesName] as const,
  ([isOpen]) => {
    if (!isOpen) return;
    search.value = "";
    const initial: Record<string, boolean> = {};
    if ((props.snapshotProjects?.length || 0) > 0) {
      initial[SNAPSHOT_GROUP_ID] = true;
    }
    if ((props.subGroups?.length || 0) > 0) {
      // Auto-expand the first bucket so the two-level list is immediately obvious
      initial[props.subGroups[0].id] = true;
    }
    expandedIds.value = initial;
  },
  { immediate: true },
);

function toggleGroup(id: string) {
  expandedIds.value = {
    ...expandedIds.value,
    [id]: !expandedIds.value[id],
  };
}

function toggleExpandAll() {
  const target = !allExpanded.value;
  const next: Record<string, boolean> = {};
  for (const id of allGroupIds.value) {
    next[id] = target;
  }
  expandedIds.value = next;
}

function formatTime(epochSeconds?: number): string {
  if (!epochSeconds || !Number.isFinite(epochSeconds) || epochSeconds <= 0) {
    return "";
  }
  const d = new Date(epochSeconds * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatDuration(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds));
  const m = Math.floor(whole / 60);
  const s = whole % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
</script>

<template>
  <AModal
    :open="open"
    :width="820"
    :centered="true"
    :footer="null"
    :z-index="1050"
    :destroy-on-close="true"
    wrap-class-name="co-drama-inter-modal-wrap"
    @cancel="emit('close')"
  >
    <template #title>
      <div class="co-drama-inter-head">
        <div class="co-drama-inter-title-line">
          <PhStack :size="18" weight="duotone" class="co-drama-inter-icon" />
          <span>《{{ seriesName || "短剧" }}》 · 中间产物</span>
        </div>
        <div class="co-drama-inter-summary">
          <ATag v-if="totalGroupCount > 0">{{ totalGroupCount }} 个分组</ATag>
          <ATag v-if="totalVideoCount > 0" color="blue">
            {{ totalVideoCount }} 条过程视频
          </ATag>
          <ATag v-if="snapshotProjects.length > 0" color="gold">
            {{ snapshotProjects.length }} 个历史工程快照
          </ATag>
          <ATag v-if="totalVideoSize > 0">
            {{ formatOutputSize(totalVideoSize) }}
          </ATag>
        </div>
      </div>
    </template>

    <div
      v-if="open"
      class="co-drama-inter-body"
      data-testid="drama-intermediate-modal"
    >
      <div class="co-drama-inter-toolbar">
        <AInput
          v-model:value="search"
          allow-clear
          size="middle"
          placeholder="搜索集数、批次、补拍文件名或工程名..."
          data-testid="drama-intermediate-search"
        >
          <template #prefix>
            <PhMagnifyingGlass :size="14" />
          </template>
        </AInput>
        <AButton
          v-if="allGroupIds.length > 0"
          size="middle"
          data-testid="drama-intermediate-toggle-all"
          @click="toggleExpandAll"
        >
          {{ allExpanded ? "全部收起" : "全部展开" }}
        </AButton>
      </div>

      <p class="co-drama-inter-hint">
        按集数与制作阶段收纳分批原片、补拍片段和历史工程快照。点击任一分组展开内部明细，不影响外层单集成果卡片。
      </p>

      <div
        v-if="filteredSnapshots.length === 0 && filteredBuckets.length === 0"
        class="co-drama-inter-empty"
      >
        没有匹配的中间产物
      </div>

      <div v-else class="co-drama-inter-groups">
        <!-- Nested Group 0: Historical Project Snapshots (when opened from Short Drama Studio) -->
        <section
          v-if="filteredSnapshots.length > 0"
          class="co-drama-inter-group"
          data-testid="drama-intermediate-group"
          data-group-kind="snapshots"
        >
          <button
            type="button"
            class="co-drama-inter-group-head"
            :aria-expanded="Boolean(expandedIds[SNAPSHOT_GROUP_ID])"
            @click="toggleGroup(SNAPSHOT_GROUP_ID)"
          >
            <span class="co-drama-inter-caret">
              <PhCaretDown
                v-if="expandedIds[SNAPSHOT_GROUP_ID]"
                :size="15"
                weight="bold"
              />
              <PhCaretRight v-else :size="15" weight="bold" />
            </span>
            <PhFolderOpen :size="16" weight="duotone" />
            <strong class="co-drama-inter-group-title">
              历史工程快照与过程副本
            </strong>
            <span class="co-drama-inter-group-meta">
              {{ filteredSnapshots.length }} 个工程
            </span>
          </button>

          <ul
            v-if="expandedIds[SNAPSHOT_GROUP_ID]"
            class="co-drama-inter-sublist"
          >
            <li
              v-for="proj in filteredSnapshots"
              :key="proj.id"
              class="co-drama-inter-row"
              data-testid="drama-intermediate-project-row"
            >
              <div class="co-drama-inter-row-main">
                <PhFilmSlate :size="16" weight="duotone" class="co-drama-inter-row-icon" />
                <div class="co-drama-inter-row-info">
                  <strong class="co-drama-inter-row-name">{{
                    proj.title.trim() || "未命名短剧"
                  }}</strong>
                  <span class="co-drama-inter-row-sub">
                    {{ proj.format }} · {{ proj.roles.length }} 位角色 ·
                    {{ proj.shots.length }} 镜 ·
                    {{
                      formatDuration(
                        proj.shots.reduce((sum, s) => sum + s.seconds, 0),
                      )
                    }}
                  </span>
                </div>
              </div>
              <div class="co-drama-inter-row-actions">
                <AButton
                  size="small"
                  @click="emit('open-project', proj.id)"
                >
                  <template #icon><PhPencilSimple :size="13" /></template>
                  打开工程
                </AButton>
                <APopconfirm
                  v-if="allowDeleteProject"
                  title="确认删除该历史工程快照？已生成的视频不会被删除。"
                  ok-text="删除"
                  cancel-text="取消"
                  @confirm="emit('delete-project', proj.id)"
                >
                  <AButton size="small" danger>
                    <template #icon><PhTrash :size="13" /></template>
                  </AButton>
                </APopconfirm>
              </div>
            </li>
          </ul>
        </section>

        <!-- Nested Groups 1..N: Video / Media Sub-Groups by Episode / Stage -->
        <section
          v-for="bucket in filteredBuckets"
          :key="bucket.id"
          class="co-drama-inter-group"
          data-testid="drama-intermediate-group"
          :data-group-id="bucket.id"
        >
          <button
            type="button"
            class="co-drama-inter-group-head"
            :aria-expanded="Boolean(expandedIds[bucket.id])"
            @click="toggleGroup(bucket.id)"
          >
            <span class="co-drama-inter-caret">
              <PhCaretDown
                v-if="expandedIds[bucket.id]"
                :size="15"
                weight="bold"
              />
              <PhCaretRight v-else :size="15" weight="bold" />
            </span>
            <PhVideoCamera :size="16" weight="duotone" />
            <strong class="co-drama-inter-group-title">{{ bucket.title }}</strong>
            <span class="co-drama-inter-group-meta">
              {{ bucket.items.length }} 条 · {{ formatOutputSize(bucket.totalSize) }}
            </span>
          </button>

          <ul v-if="expandedIds[bucket.id]" class="co-drama-inter-sublist">
            <li
              v-for="item in bucket.items"
              :key="item.id"
              class="co-drama-inter-row"
              data-testid="drama-intermediate-item-row"
            >
              <div class="co-drama-inter-row-main">
                <PhVideoCamera
                  :size="15"
                  weight="duotone"
                  class="co-drama-inter-row-icon"
                />
                <div class="co-drama-inter-row-info">
                  <strong class="co-drama-inter-row-name" :title="item.filename">
                    {{ item.filename }}
                  </strong>
                  <span class="co-drama-inter-row-sub">
                    <span>{{ formatOutputSize(item.size) }}</span>
                    <span v-if="item.created_at">
                      · {{ formatTime(item.created_at) }}
                    </span>
                    <span v-if="item.cu_consumed && item.cu_consumed > 0">
                      · {{ item.cu_consumed.toFixed(2) }} CU
                    </span>
                    <span v-if="item.gpu_name"> · {{ item.gpu_name }}</span>
                  </span>
                </div>
              </div>
              <div class="co-drama-inter-row-actions">
                <AButton
                  size="small"
                  type="primary"
                  ghost
                  data-testid="drama-intermediate-play-btn"
                  @click="emit('play-output', item, bucket)"
                >
                  <template #icon><PhPlay :size="13" weight="fill" /></template>
                  播放
                </AButton>
                <AButton
                  v-if="allowDownload"
                  size="small"
                  :loading="Boolean(downloadingOutputIds[item.id])"
                  @click="emit('download-output', item)"
                >
                  <template #icon><PhDownloadSimple :size="13" /></template>
                </AButton>
                <APopconfirm
                  v-if="allowDeleteOutput"
                  title="确认删除这条中间产物？"
                  ok-text="删除"
                  cancel-text="取消"
                  @confirm="emit('delete-output', item)"
                >
                  <AButton
                    size="small"
                    danger
                    :loading="Boolean(deletingOutputIds[item.id])"
                  >
                    <template #icon><PhTrash :size="13" /></template>
                  </AButton>
                </APopconfirm>
              </div>
            </li>
          </ul>
        </section>
      </div>
    </div>
  </AModal>
</template>

<style scoped>
.co-drama-inter-head {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-right: 28px;
}
.co-drama-inter-title-line {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  font-weight: 600;
}
.co-drama-inter-icon {
  color: var(--co-accent, #3b82f6);
}
.co-drama-inter-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.co-drama-inter-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  max-height: min(74vh, 660px);
}
.co-drama-inter-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
}
.co-drama-inter-hint {
  margin: 0;
  flex: 0 0 auto;
  font-size: 12.5px;
  color: var(--co-secondary-text, rgba(148, 163, 184, 0.9));
}
.co-drama-inter-empty {
  padding: 36px 16px;
  text-align: center;
  color: var(--co-secondary-text, rgba(148, 163, 184, 0.9));
  border: 1px dashed var(--co-border-secondary, rgba(148, 163, 184, 0.25));
  border-radius: 12px;
}
.co-drama-inter-groups {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
  padding-right: 4px;
}
.co-drama-inter-group {
  flex: 0 0 auto;
  border: 1px solid var(--co-border-secondary, rgba(148, 163, 184, 0.22));
  border-radius: 12px;
  background: var(--co-surface, rgba(255, 255, 255, 0.03));
  overflow: hidden;
}
.co-drama-inter-group-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 14px;
  background: transparent;
  border: 0;
  color: inherit;
  cursor: pointer;
  text-align: left;
  transition: background-color 0.15s ease;
}
.co-drama-inter-group-head:hover {
  background: var(--co-soft-hover, rgba(148, 163, 184, 0.08));
}
.co-drama-inter-caret {
  display: inline-flex;
  align-items: center;
  color: var(--co-text-secondary, rgba(148, 163, 184, 0.9));
}
.co-drama-inter-group-title {
  flex: 1;
  min-width: 0;
  font-size: 13.5px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.co-drama-inter-group-meta {
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--co-text-secondary, rgba(148, 163, 184, 0.9));
  font-variant-numeric: tabular-nums;
}
.co-drama-inter-sublist {
  list-style: none;
  margin: 0;
  padding: 4px 10px 10px;
  border-top: 1px solid var(--co-border-secondary, rgba(148, 163, 184, 0.16));
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.co-drama-inter-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--co-elevated, rgba(148, 163, 184, 0.06));
}
.co-drama-inter-row-main {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  flex: 1;
}
.co-drama-inter-row-icon {
  flex: 0 0 auto;
  color: var(--co-accent, #3b82f6);
}
.co-drama-inter-row-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.co-drama-inter-row-name {
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.co-drama-inter-row-sub {
  font-size: 11.5px;
  color: var(--co-text-secondary, rgba(148, 163, 184, 0.9));
  font-variant-numeric: tabular-nums;
}
.co-drama-inter-row-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
}
@media (max-width: 600px) {
  .co-drama-inter-body {
    max-height: calc(100dvh - 150px);
  }
  .co-drama-inter-group-head {
    padding: 10px 10px;
    gap: 6px;
  }
  .co-drama-inter-row {
    flex-direction: column;
    align-items: stretch;
  }
  .co-drama-inter-row-actions {
    justify-content: flex-end;
  }
}
</style>
