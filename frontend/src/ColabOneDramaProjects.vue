<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  PhClockCounterClockwise,
  PhDotsThree,
  PhFilmSlate,
  PhFolderOpen,
  PhMagnifyingGlass,
  PhPencilSimple,
  PhPlus,
  PhTrash,
} from "@phosphor-icons/vue";
import { colabOneDramaClock } from "./colabOneDramaProduction";
import {
  colabOneDramaPhases,
  type ColabOneDramaProject,
} from "./colabOneShortDrama";

const props = defineProps<{
  projects: ColabOneDramaProject[];
  current: string;
  photos: Record<string, string>;
}>();
const emit = defineEmits<{
  select: [id: string];
  create: [];
  import: [];
  remove: [id: string];
}>();

const search = ref("");
const openMenuId = ref("");

// The shelf only previews existing material. A cast portrait never becomes a shot frame.
function cover(project: ColabOneDramaProject) {
  for (const shot of project.shots) {
    for (const id of [shot.firstFrame, shot.image, shot.lastFrame]) {
      if (id && props.photos[id]) return [props.photos[id]];
    }
  }
  return project.roles
    .map((role) => props.photos[role.photos[0]])
    .filter(Boolean)
    .slice(0, project.id === props.current ? 4 : 2);
}

function deliveryStatus(project: ColabOneDramaProject) {
  const ready = project.versions.filter((v) => !!v.output);
  if (ready.some((v) => v.pass === "final"))
    return { label: "已有正式版", tone: "success" as const };
  if (ready.some((v) => v.pass === "draft"))
    return { label: "已有初剪", tone: "accent" as const };
  return null;
}

const allCards = computed(() => {
  const last = props.projects.find((p) => p.id === props.current);
  const projects = last
    ? [last, ...props.projects.filter((p) => p !== last)]
    : props.projects;
  return projects.map((project) => {
    const { id, title, roles, shots, step, index, format, story } = project;
    const duration = shots.reduce((sum, shot) => sum + shot.seconds, 0);
    return {
      id,
      recent: id === props.current,
      title: title.trim() || "未命名短剧",
      images: cover(project),
      summary:
        story.trim().slice(0, 120) || roles.map((r) => r.name).join("、"),
      badge: deliveryStatus(project),
      details: [
        (format === "16:9" ? "横屏 " : "竖屏 ") + format,
        roles.length + " 位角色",
        shots.length + " 镜",
        duration && colabOneDramaClock(duration),
      ].filter(Boolean),
      stage:
        (colabOneDramaPhases.find((item) => item.id === step)?.name ||
          colabOneDramaPhases[0].name) +
        (step === 1 && shots[index] ? " · 第 " + (index + 1) + " 镜" : ""),
    };
  });
});

const cards = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return allCards.value;
  return allCards.value.filter(
    (card) =>
      card.title.toLowerCase().includes(q) ||
      card.summary.toLowerCase().includes(q),
  );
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
      <button type="button" class="co-btn co-small" @click="search = ''">
        显示全部工程
      </button>
    </div>
    <div v-else class="co-project-list">
      <div
        v-for="card in cards"
        :key="card.id"
        class="co-project-item"
        :class="{
          'is-recent': card.recent,
          'has-open-menu': openMenuId === card.id,
        }"
      >
        <button
          type="button"
          class="co-project-card"
          :class="{ 'is-recent': card.recent }"
          @click="emit('select', card.id)"
        >
          <span class="co-project-cover" aria-hidden="true">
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
          </span>
          <span class="co-project-info">
            <span class="co-project-badges">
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
            <span class="co-meta"
              ><span v-for="detail in card.details" :key="detail">{{
                detail
              }}</span></span
            >
            <span v-if="card.summary" class="co-project-summary">{{
              card.summary
            }}</span>
            <span class="co-project-status">
              <span>{{ card.stage }}</span>
              <span v-if="card.recent" class="co-project-continue">
                <PhPencilSimple />继续创作
              </span>
            </span>
          </span>
        </button>
        <div class="co-project-menu-wrap">
          <button
            type="button"
            class="co-btn co-tool co-project-more"
            :aria-label="'更多操作：《' + card.title + '》'"
            title="更多操作"
            aria-haspopup="menu"
            :aria-expanded="openMenuId === card.id"
            @click.stop="toggleMenu(card.id)"
          >
            <PhDotsThree weight="bold" :size="18" />
          </button>
          <div
            v-if="openMenuId === card.id"
            class="co-project-menu"
            role="group"
            :aria-label="'《' + card.title + '》更多操作'"
          >
            <button
              type="button"
              class="co-btn co-small co-quiet co-project-menu-item"
              @click="
                openMenuId = '';
                emit('select', card.id);
              "
            >
              <PhPencilSimple :size="15" />打开工程
            </button>
            <button
              type="button"
              class="co-btn co-small co-quiet co-project-menu-item co-project-delete"
              :aria-label="'删除工程《' + card.title + '》'"
              aria-haspopup="dialog"
              @click="emit('remove', card.id)"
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
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
.co-project-item.has-open-menu {
  z-index: 8;
}
.co-project-item.is-recent {
  grid-column: 1 / -1;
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
  border: 1px solid var(--co-border-secondary);
  border-radius: var(--co-radius-lg, 16px);
  overflow: hidden;
  background: var(--co-surface);
  box-shadow: var(--co-card-shadow);
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    transform 0.16s ease;
}
#co-short-drama .co-project-card:hover {
  background: var(--co-elevated);
  border-color: color-mix(in srgb, var(--co-accent) 44%, var(--co-border));
  box-shadow: var(--co-card-shadow-hover);
  transform: translateY(-1px);
}
#co-short-drama .co-project-card.is-recent {
  grid-template-columns: 42% minmax(0, 1fr);
  border-color: color-mix(in srgb, var(--co-accent) 26%, var(--co-border));
}
.co-project-cover {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 136px;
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
.is-recent .co-project-cover {
  min-height: clamp(196px, 23cqi, 244px);
  font-size: 56px;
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
.is-recent .co-project-info {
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
.is-recent .co-project-name {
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
  #co-short-drama .co-project-card.is-recent {
    grid-template-columns: minmax(0, 1fr);
  }
  .co-project-cover,
  .is-recent .co-project-cover {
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
