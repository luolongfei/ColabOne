<script setup lang="ts">
import { computed, ref } from "vue";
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
const search = ref("");
const options = ref(false);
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
const visible = computed(() =>
  props.entries.filter(({ role, origin }) =>
    [role.name, origin].some((t) =>
      t.toLowerCase().includes(search.value.trim().toLowerCase()),
    ),
  ),
);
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
          class="co-btn co-tool"
          :disabled="loading"
          aria-label="刷新角色库"
          title="刷新角色库"
          @click="emit('refresh')"
        >
          <PhArrowsClockwise />
        </button>
        <button
          class="co-btn co-tool"
          title="管理角色来源"
          aria-label="管理角色来源"
          :aria-expanded="options"
          @click="options = !options"
        >
          <PhDotsThree weight="bold" />
        </button>
      </div>
    </div>
    <div
      v-if="options || (!entries.length && !loading)"
      class="co-row co-gap co-source-controls"
    >
      <button
        v-if="desktop"
        class="co-btn co-small"
        :disabled="loading"
        @click="emit('link')"
      >
        <PhFolderOpen />{{ linked ? "更换定妆库" : "关联定妆库" }}
      </button>
      <button class="co-btn co-small" @click="emit('folders')">
        <PhFolderOpen />导入定妆文件夹
      </button>
      <button
        v-if="desktop && linked"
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
    <p v-if="warning" role="status">{{ warning }}</p>
    <div
      v-if="visible.length"
      class="co-people"
      :class="{ 'is-many': visible.length > 4 }"
    >
      <article
        class="co-library-person"
        v-for="entry in visible"
        :key="entry.role.id"
      >
        <button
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
          <button
            type="button"
            class="co-btn co-tool co-role-delete"
            :aria-label="'删除角色「' + entry.role.name + '」'"
            title="删除角色"
            aria-haspopup="dialog"
            @click="emit('deleteRole', entry)"
          >
            <PhTrash :size="16" />
          </button>
        </div>
      </article>
    </div>
    <div v-else class="co-empty">
      <PhUser :size="32" />
      <h3>
        {{
          loading
            ? "正在读取角色库"
            : search
              ? "没有匹配的角色"
              : "还没有保存的角色"
        }}
      </h3>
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
  & .co-source-controls {
    padding: 12px 14px;
    background: var(--co-surface);
    border: 1px solid var(--co-border);
    border-radius: var(--co-radius-md, 12px);
    box-shadow: var(--co-card-shadow);
  }
  & .co-people {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 14px;
  }
  @container (min-width: 994px) {
    & .co-people.is-many {
      grid-template-columns: repeat(5, minmax(0, 1fr));
    }
  }
  & .co-library-person {
    display: flex;
    flex-direction: column;
    border-radius: var(--co-radius-md, 12px);
    border: 1px solid var(--co-border);
    background: var(--co-surface);
    box-shadow: var(--co-card-shadow);
    overflow: hidden;
    transition:
      border-color 0.16s ease,
      box-shadow 0.16s ease,
      transform 0.16s ease;
  }
  & .co-library-person:hover {
    border-color: color-mix(in srgb, var(--co-accent) 46%, var(--co-border));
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
    padding: 11px 12px 10px;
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
    padding: 1px 6px;
    border-radius: 5px;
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
    background: color-mix(in srgb, #8b5cf6 14%, transparent);
    color: light-dark(#6d28d9, #c4b5fd);
  }
  & .co-person-action {
    flex-wrap: nowrap;
    padding: 0 10px 10px;
    gap: 6px;
  }
  & .co-person-action .co-btn {
    flex: 1;
    min-width: 0;
    min-height: 32px;
    padding-inline: 6px;
    background: var(--co-elevated);
    border-color: var(--co-border-secondary);
  }
  & .co-person-action .co-btn:hover:enabled {
    background: var(--co-soft-hover);
    border-color: color-mix(in srgb, var(--co-accent) 36%, var(--co-border));
  }
  & .co-person-action .co-tool.co-role-delete {
    flex: 0 0 auto;
    width: 32px;
    min-height: 32px;
    padding: 0;
    background: var(--co-elevated);
    border-color: var(--co-border-secondary);
  }
  @media (pointer: coarse) {
    & .co-person-action .co-btn,
    & .co-person-action .co-tool.co-role-delete {
      min-height: 38px;
    }
    & .co-person-action .co-tool.co-role-delete {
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
      padding: 9px 10px 8px;
    }
    & .co-person-action {
      padding: 0 8px 8px;
      gap: 5px;
    }
    & .co-person-action .co-btn:not(.co-tool) {
      padding-inline: 5px;
      font-size: 12px;
      gap: 4px;
      white-space: nowrap;
      overflow-wrap: normal;
    }
    & .co-person-action .co-btn:not(.co-tool) svg {
      width: 13px;
      height: 13px;
    }
    & .co-person-action .co-tool.co-role-delete {
      width: 36px;
      min-width: 36px;
    }
  }
}
</style>
