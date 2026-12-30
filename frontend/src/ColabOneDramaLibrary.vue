<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  PhUser,
  PhPlus,
  PhArrowsClockwise,
  PhCheck,
  PhFolderOpen,
  PhDotsThree,
  PhEye,
  PhMagnifyingGlass,
  PhPencilSimple,
  PhTrash,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import type { ColabOneDramaRole } from "./colabOneShortDrama";
import {
  colabOneSameDramaGallery,
  type ColabOneDramaEntry,
} from "./colabOneDramaLibrary";

const props = defineProps<{
  entries: ColabOneDramaEntry[];
  photos: Record<string, string>;
  cast?: ColabOneDramaRole[];
  desktop: boolean;
  linked: boolean;
  loading: boolean;
  warning: string;
  hiddenCount?: number;
}>();
const emit = defineEmits<{
  refresh: [];
  link: [];
  unlink: [];
  folders: [];
  restoreHidden: [];
  choose: [role: ColabOneDramaRole, action: "view" | "join" | "edit"];
  remove: [id: string];
  deleteRole: [entry: ColabOneDramaEntry];
}>();

type SourceFilter = "all" | "in_cast" | "本机" | "定妆库" | "漫剧工坊";
const search = ref("");
const options = ref(false);
const sourceFilter = ref<SourceFilter>("all");
const openMenuId = ref("");

const selected = (role: ColabOneDramaRole) =>
  props.cast?.find((r) => r.id === role.id || r.name === role.name);

function changed(role: ColabOneDramaRole) {
  const actor = selected(role);
  if (!actor || !role.photos.length || colabOneSameDramaGallery(actor, role))
    return false;
  return (
    actor.photos.length !== role.photos.length ||
    role.photos.some((id) => !actor.photos.includes(id))
  );
}

const filterTabs = computed(() => {
  const items: { id: SourceFilter; label: string; count: number }[] = [
    { id: "all", label: "全部", count: props.entries.length },
  ];
  if (props.cast) {
    items.push({
      id: "in_cast",
      label: "本剧已选",
      count: props.entries.filter((e) => !!selected(e.role)).length,
    });
  }
  for (const origin of ["本机", "定妆库", "漫剧工坊"] as const) {
    const count = props.entries.filter((e) => e.origin === origin).length;
    if (count > 0) items.push({ id: origin, label: origin, count });
  }
  return items;
});

const visible = computed(() => {
  const q = search.value.trim().toLowerCase();
  return props.entries.filter((entry) => {
    if (sourceFilter.value === "in_cast" && !selected(entry.role)) return false;
    if (
      sourceFilter.value !== "all" &&
      sourceFilter.value !== "in_cast" &&
      entry.origin !== sourceFilter.value
    )
      return false;
    if (!q) return true;
    return [entry.role.name, entry.origin].some((t) =>
      t.toLowerCase().includes(q),
    );
  });
});

watch(
  filterTabs,
  (tabs) => {
    if (
      sourceFilter.value !== "all" &&
      !tabs.some((tab) => tab.id === sourceFilter.value)
    ) {
      sourceFilter.value = "all";
    }
  },
  { immediate: true },
);

watch(
  () => props.entries.map((e) => e.role.id).join(","),
  () => {
    if (
      openMenuId.value &&
      !props.entries.some((e) => e.role.id === openMenuId.value)
    ) {
      openMenuId.value = "";
    }
  },
);

function toggleMenu(id: string) {
  openMenuId.value = openMenuId.value === id ? "" : id;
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
          node.matches(".co-card-menu-wrap, dialog"),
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
  <div class="co-stack co-library-browser">
    <div class="co-row co-between">
      <div class="co-row co-gap">
        <b>全部角色 · {{ entries.length }}</b>
        <span v-if="cast" class="co-meta">本剧已选 {{ cast.length }} 人</span>
        <span v-if="linked" class="co-meta co-linked"
          ><PhCheck />已关联定妆库</span
        >
      </div>
      <div class="co-row co-gap">
        <label class="co-cast-search">
          <PhMagnifyingGlass :size="14" aria-hidden="true" />
          <input
            v-model="search"
            type="search"
            aria-label="搜索角色"
            placeholder="搜索角色或来源"
          />
        </label>
        <button
          v-if="desktop"
          type="button"
          class="co-btn co-tool"
          :disabled="loading"
          aria-label="刷新角色库"
          title="刷新角色库"
          @click="emit('refresh')"
        >
          <PhArrowsClockwise />
        </button>
        <button
          type="button"
          class="co-btn co-tool co-source-trigger"
          title="管理角色来源"
          aria-label="管理角色来源"
          :aria-expanded="options"
          @click="options = !options"
        >
          <PhDotsThree weight="bold" />
          <span
            v-if="hiddenCount"
            class="co-source-dot"
            :title="'有 ' + hiddenCount + ' 位已移除角色可恢复'"
            >{{ hiddenCount }}</span
          >
        </button>
      </div>
    </div>

    <div
      v-if="filterTabs.length > 2"
      class="co-library-filters"
      role="group"
      aria-label="按来源筛选角色"
    >
      <button
        v-for="tab in filterTabs"
        :key="tab.id"
        type="button"
        class="co-seg-pill"
        :class="{ 'is-active': sourceFilter === tab.id }"
        :aria-pressed="sourceFilter === tab.id"
        @click="sourceFilter = tab.id"
      >
        {{ tab.label }}<span>{{ tab.count }}</span>
      </button>
    </div>

    <div
      v-if="options || (!entries.length && !loading)"
      class="co-row co-gap co-source-controls"
    >
      <button
        v-if="desktop"
        type="button"
        class="co-btn co-small"
        :disabled="loading"
        @click="emit('link')"
      >
        <PhFolderOpen />{{ linked ? "更换定妆库" : "关联定妆库" }}
      </button>
      <button type="button" class="co-btn co-small" @click="emit('folders')">
        <PhFolderOpen />导入定妆文件夹
      </button>
      <button
        v-if="desktop && linked"
        type="button"
        class="co-btn co-small co-quiet"
        :disabled="loading"
        @click="emit('unlink')"
      >
        断开关联
      </button>
      <button
        v-if="hiddenCount"
        type="button"
        class="co-btn co-small co-quiet"
        @click="emit('restoreHidden')"
      >
        恢复已移除角色（{{ hiddenCount }}）
      </button>
      <p v-if="desktop" class="co-hint">
        关联后每次打开都会读取最新定妆。更换或断开关联不会改动原图和已有工程。
      </p>
    </div>
    <p v-if="warning" role="status" class="co-library-warning">
      <PhWarningCircle :size="15" />{{ warning }}
    </p>
    <div
      v-if="visible.length"
      class="co-people"
      :class="{ 'is-many': visible.length > 4 }"
    >
      <article
        class="co-library-person"
        :class="{ 'has-open-menu': openMenuId === entry.role.id }"
        v-for="entry in visible"
        :key="entry.role.id"
      >
        <button
          type="button"
          class="co-person-main"
          :aria-label="'查看' + entry.role.name + '的全部定妆照'"
          @click="emit('choose', entry.role, 'view')"
        >
          <span class="co-photo">
            <img
              v-if="photos[entry.role.photos[0]] || entry.preview"
              :src="photos[entry.role.photos[0]] || entry.preview"
              alt=""
              decoding="async"
              loading="lazy"
            />
            <PhUser v-else :size="40" />
            <span v-if="selected(entry.role)" class="co-chosen-label"
              ><PhCheck weight="bold" />本剧已选</span
            >
          </span>
          <span class="co-person-info">
            <strong>{{ entry.role.name }}</strong>
            <span class="co-meta co-person-meta">
              <span class="co-origin-badge" :data-origin="entry.origin">{{
                entry.origin
              }}</span>
              <span>{{ entry.role.photos.length }} 张照片</span>
            </span>
          </span>
        </button>
        <div class="co-row co-gap co-person-action">
          <template v-if="cast">
            <button
              v-if="!selected(entry.role)"
              type="button"
              class="co-btn co-small"
              @click="emit('choose', entry.role, 'join')"
            >
              <PhPlus />加入本剧
            </button>
            <button
              v-else-if="changed(entry.role)"
              type="button"
              class="co-btn co-small"
              @click="emit('choose', entry.role, 'join')"
            >
              更新本剧定妆
            </button>
            <button
              v-else
              type="button"
              class="co-btn co-quiet co-small"
              @click="emit('remove', selected(entry.role)!.id)"
            >
              移出本剧
            </button>
          </template>
          <button
            v-else-if="entry.origin === '本机'"
            type="button"
            class="co-btn co-quiet co-small"
            @click="emit('choose', entry.role, 'edit')"
          >
            <PhPencilSimple />编辑库中角色
          </button>
          <button
            v-else
            type="button"
            class="co-btn co-quiet co-small"
            @click="emit('choose', entry.role, 'view')"
          >
            <PhEye />查看定妆
          </button>
          <div class="co-card-menu-wrap">
            <button
              type="button"
              class="co-btn co-tool co-card-more"
              :aria-label="'更多操作：' + entry.role.name"
              title="更多操作"
              aria-haspopup="menu"
              :aria-expanded="openMenuId === entry.role.id"
              @click.stop="toggleMenu(entry.role.id)"
            >
              <PhDotsThree weight="bold" :size="16" />
            </button>
            <div
              v-if="openMenuId === entry.role.id"
              class="co-card-menu"
              role="group"
              :aria-label="entry.role.name + '更多操作'"
            >
              <button
                type="button"
                class="co-btn co-small co-quiet co-card-menu-item"
                @click="
                  openMenuId = '';
                  emit('choose', entry.role, 'view');
                "
              >
                <PhEye :size="15" />查看定妆
              </button>
              <button
                v-if="cast && entry.origin === '本机'"
                type="button"
                class="co-btn co-small co-quiet co-card-menu-item"
                @click="
                  openMenuId = '';
                  emit('choose', entry.role, 'edit');
                "
              >
                <PhPencilSimple :size="15" />编辑库中角色
              </button>
              <button
                type="button"
                class="co-btn co-small co-quiet co-card-menu-item co-role-delete"
                :aria-label="'删除角色「' + entry.role.name + '」'"
                aria-haspopup="dialog"
                @click="emit('deleteRole', entry)"
              >
                <PhTrash :size="15" />删除角色
              </button>
            </div>
          </div>
        </div>
      </article>
    </div>
    <div v-else class="co-empty">
      <PhUser :size="32" />
      <h3>
        {{
          loading
            ? "正在读取角色库"
            : search || sourceFilter !== "all"
              ? "没有匹配的角色"
              : "还没有保存的角色"
        }}
      </h3>
      <button
        v-if="sourceFilter !== 'all' || search"
        type="button"
        class="co-btn co-small"
        @click="
          sourceFilter = 'all';
          search = '';
        "
      >
        查看全部角色
      </button>
    </div>
    <p class="co-hint">
      {{
        cast
          ? "点击照片查看全部定妆。加入后，本剧的人设和妆造可以单独调整。"
          : "点击照片查看全部定妆。打开工程后，可从这里选择出场角色。"
      }}
    </p>
  </div>
</template>
<style>
#co-short-drama .co-app .co-library-browser {
  & .co-linked {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 9px;
    border-radius: var(--co-radius-pill, 9999px);
    background: var(--co-success-bg);
    border: 1px solid var(--co-success-border);
    color: var(--co-success-text);
    font-size: 12px;
    font-weight: 500;
  }
  & .co-cast-search {
    position: relative;
    display: inline-flex;
    align-items: center;
    width: 210px;
    max-width: 50cqi;
  }
  & .co-cast-search > svg {
    position: absolute;
    left: 11px;
    color: var(--co-muted);
    pointer-events: none;
    z-index: 1;
  }
  & .co-cast-search > input:not([type="range"]) {
    padding-left: 32px;
    font-size: 13px;
    min-height: 32px;
  }
  & .co-source-trigger {
    position: relative;
  }
  & .co-source-dot {
    position: absolute;
    top: -4px;
    right: -4px;
    min-width: 16px;
    height: 16px;
    padding: 0 4px;
    border-radius: var(--co-radius-pill, 9999px);
    background: var(--co-warning);
    color: #fff;
    font-size: 10.5px;
    font-weight: 600;
    display: grid;
    place-items: center;
    font-variant-numeric: tabular-nums;
  }
  & .co-library-filters {
    display: inline-flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 2px;
    padding: 3px;
    width: fit-content;
    max-width: 100%;
    border-radius: var(--co-radius-pill, 9999px);
    background: var(--co-subpill-track);
    border: 1px solid var(--co-border-secondary);
  }
  & .co-seg-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    min-height: 28px;
    padding: 4px 12px;
    border-radius: var(--co-radius-pill, 9999px);
    font-size: 12.5px;
    font-weight: 500;
    color: var(--co-secondary-text);
    & span {
      font-size: 11.5px;
      color: var(--co-muted);
      font-variant-numeric: tabular-nums;
    }
    &:hover {
      color: var(--co-text);
    }
    &.is-active {
      background: var(--co-subpill-active-bg);
      color: var(--co-subpill-active-text);
      font-weight: 600;
      box-shadow:
        0 0 0 1px var(--co-subpill-active-border),
        var(--co-subpill-active-shadow);
    }
  }
  & .co-source-controls {
    padding: 12px 16px;
    background: var(--co-surface);
    border: 1px solid var(--co-border-secondary);
    border-radius: var(--co-radius-md, 12px);
    box-shadow: var(--co-card-shadow);
  }
  & .co-library-warning {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 14px;
    border-radius: var(--co-radius, 10px);
    background: var(--co-warning-bg);
    border: 1px solid var(--co-warning-border);
    color: var(--co-warning-text);
    font-size: 13px;
  }
  & .co-people {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 16px;
  }
  @container (min-width: 994px) {
    & .co-people.is-many {
      grid-template-columns: repeat(5, minmax(0, 1fr));
    }
  }
  & .co-library-person {
    position: relative;
    display: flex;
    flex-direction: column;
    border-radius: var(--co-radius-lg, 16px);
    border: 1px solid var(--co-border-secondary);
    background: var(--co-surface);
    box-shadow: var(--co-card-shadow);
    overflow: visible;
    transition:
      border-color 0.16s ease,
      box-shadow 0.16s ease,
      transform 0.16s ease;
    &.has-open-menu {
      z-index: 8;
    }
  }
  & .co-library-person:hover {
    border-color: color-mix(in srgb, var(--co-accent) 44%, var(--co-border));
    box-shadow: var(--co-card-shadow-hover);
    transform: translateY(-1px);
  }
  & .co-library-person .co-person-main {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    text-align: left;
    flex: 1;
    cursor: pointer;
    outline-offset: -3px;
    border-radius: var(--co-radius-lg, 16px) var(--co-radius-lg, 16px) 0 0;
    overflow: hidden;
  }
  & .co-photo {
    display: grid;
    position: relative;
    place-items: center;
    aspect-ratio: 4/4.45;
    overflow: hidden;
    background: var(--co-track);
    color: var(--co-muted);
  }
  & .co-photo img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: 50% 25%;
  }
  & .co-person-info {
    display: grid;
    gap: 5px;
    padding: 12px 12px 10px;
  }
  & .co-person-info strong {
    font-size: 14.5px;
    line-height: 1.35;
    color: var(--co-text);
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    overflow: hidden;
  }
  & .co-person-meta {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }
  & .co-origin-badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 7px;
    border-radius: var(--co-radius-pill, 9999px);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
    background: var(--co-track);
    color: var(--co-secondary-text);
  }
  & .co-origin-badge[data-origin="本机"] {
    background: var(--co-selected);
    color: var(--co-accent-strong);
  }
  & .co-origin-badge[data-origin="定妆库"] {
    background: var(--co-success-bg);
    color: var(--co-success-text);
  }
  & .co-origin-badge[data-origin="漫剧工坊"] {
    background: var(--co-warning-bg);
    color: var(--co-warning-text);
  }
  & .co-person-action {
    flex-wrap: nowrap;
    padding: 0 10px 10px;
    gap: 6px;
  }
  & .co-person-action > .co-btn {
    flex: 1;
    min-width: 0;
    min-height: 32px;
    padding-inline: 8px;
    background: var(--co-elevated);
    border-color: var(--co-border-secondary);
  }
  & .co-person-action > .co-btn:hover:enabled {
    background: var(--co-soft-hover);
    border-color: color-mix(in srgb, var(--co-accent) 36%, var(--co-border));
  }
  & .co-card-menu-wrap {
    position: relative;
    flex: 0 0 auto;
  }
  & .co-card-more {
    width: 32px;
    min-height: 32px;
    padding: 0;
    border: 1px solid var(--co-border-secondary);
    background: var(--co-elevated);
    color: var(--co-secondary-text);
  }
  & .co-card-menu {
    position: absolute;
    right: 0;
    bottom: calc(100% + 6px);
    width: max-content;
    min-width: 144px;
    padding: 5px;
    border-radius: var(--co-radius-md, 12px);
    background: var(--co-elevated);
    border: 1px solid var(--co-border);
    box-shadow: var(--co-toast-shadow);
    display: grid;
    gap: 2px;
    z-index: 12;
  }
  & .co-card-menu-item {
    justify-content: flex-start;
    width: 100%;
    padding: 6px 10px;
    min-height: 32px;
    font-size: 13px;
    white-space: nowrap;
    overflow-wrap: normal;
    border-radius: var(--co-radius-sm, 8px);
  }
  & .co-card-menu-item.co-role-delete {
    color: var(--co-danger-text);
  }
  @media (pointer: coarse) {
    & .co-person-action > .co-btn,
    & .co-card-more {
      min-height: 38px;
    }
    & .co-card-more {
      width: 38px;
    }
  }
  & .co-library-person .co-chosen-label {
    display: inline-flex;
    gap: 4px;
    align-items: center;
    position: absolute;
    bottom: 8px;
    left: 8px;
    padding: 3px 8px;
    background: rgba(15, 23, 42, 0.8);
    border: 1px solid rgba(59, 130, 246, 0.45);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    color: #fff;
    border-radius: var(--co-radius-pill, 9999px);
    font-size: 11.5px;
    font-weight: 500;
  }
  @container (max-width:850px) {
    & .co-people {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
  @container (max-width:610px) {
    & .co-people {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }
    & .co-person-info {
      padding: 10px 10px 8px;
    }
    & .co-person-action {
      padding: 0 8px 8px;
      gap: 5px;
    }
    & .co-person-action > .co-btn:not(.co-tool) {
      padding-inline: 5px;
      font-size: 12px;
      gap: 4px;
      white-space: nowrap;
      overflow-wrap: normal;
    }
    & .co-person-action > .co-btn:not(.co-tool) svg {
      width: 13px;
      height: 13px;
    }
    & .co-card-more {
      width: 36px;
      min-width: 36px;
    }
  }
}
</style>
