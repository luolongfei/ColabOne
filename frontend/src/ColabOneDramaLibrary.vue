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
        <label class="co-cast-search"
          ><input
            v-model="search"
            type="search"
            aria-label="搜索角色"
            placeholder="搜索角色或来源"
        /></label>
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
            <span class="co-meta"
              >{{ entry.origin }} · {{ entry.role.photos.length }} 张照片</span
            >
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
#co-short-drama .co-library-browser {
  & .co-linked {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    color: var(--co-action);
  }
  & .co-cast-search {
    width: 195px;
    max-width: 50cqi;
  }
  & .co-source-controls {
    padding: 12px;
    border: 1px solid var(--co-line);
    border-radius: 12px;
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
    display: flex;
    flex-direction: column;
    border-radius: var(--co-round);
    border: 1px solid var(--co-line);
    background: var(--co-surface);
    overflow: hidden;
  }
  & .co-library-person:hover {
    border-color: var(--co-action);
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
    background: var(--co-fill);
    color: var(--co-dim);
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
    gap: 3px;
    padding: 12px 14px;
  }
  & .co-person-info strong {
    font-size: 16px;
  }
  & .co-person-action {
    flex-wrap: nowrap;
    padding: 0 12px 12px;
  }
  & .co-person-action .co-btn {
    flex: 1;
    min-width: 0;
    min-height: 34px;
    padding-inline: 6px;
    background: var(--co-bg);
  }
  & .co-person-action .co-tool.co-role-delete {
    flex: 0 0 auto;
    width: 34px;
    min-height: 34px;
    padding: 0;
    border-color: var(--co-line);
  }
  @media (pointer: coarse) {
    & .co-person-action .co-btn,
    & .co-person-action .co-tool.co-role-delete {
      min-height: 40px;
    }
    & .co-person-action .co-tool.co-role-delete {
      width: 40px;
    }
  }
  & .co-library-person .co-chosen-label {
    display: inline-flex;
    gap: 4px;
    align-items: center;
    position: absolute;
    bottom: 10px;
    left: 10px;
    padding: 4px 8px;
    background: #111b;
    color: white;
    border-radius: 7px;
    font-size: 12px;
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
      padding: 10px;
    }
    & .co-person-action {
      padding: 0 8px 8px;
      gap: 6px;
    }
    & .co-person-action .co-btn:not(.co-tool) {
      padding-inline: 4px;
    }
  }
}
</style>
