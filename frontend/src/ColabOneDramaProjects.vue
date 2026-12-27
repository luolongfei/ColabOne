<script setup lang="ts">
import { computed } from "vue";
import {
  PhClockCounterClockwise,
  PhFilmSlate,
  PhFolderOpen,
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

const cards = computed(() => {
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
</script>

<template>
  <section class="co-project-shelf" aria-label="我的工程">
    <header
      class="co-row co-between co-hero"
      :class="{ 'is-empty': !cards.length }"
    >
      <h2>我的工程</h2>
      <div v-if="!cards.length" class="co-project-start">
        <PhFilmSlate weight="duotone" :size="56" />
        <h3>开始第一部短剧</h3>
        <p>新建工程开始选角，或打开本机的短剧工程文件。</p>
      </div>
      <div class="co-row co-gap">
        <button type="button" class="co-btn" @click="emit('import')">
          <PhFolderOpen />打开工程
        </button>
        <button type="button" class="co-btn co-primary" @click="emit('create')">
          <PhPlus />新建工程
        </button>
      </div>
    </header>
    <div v-if="cards.length" class="co-project-list">
      <div
        v-for="card in cards"
        :key="card.id"
        class="co-project-item"
        :class="{ 'is-recent': card.recent }"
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
            <span v-if="card.recent" class="co-project-recent">
              <PhClockCounterClockwise :size="16" />上次打开
            </span>
            <strong class="co-project-name" :title="card.title">{{
              card.title
            }}</strong>
            <span class="co-meta"
              ><span v-for="detail in card.details" :key="detail">{{
                detail
              }}</span></span
            >
            <span
              v-if="card.recent && card.summary"
              class="co-project-summary"
              >{{ card.summary }}</span
            >
            <span class="co-project-status">
              <span>{{ card.stage }}</span>
              <span v-if="card.recent" class="co-project-continue">
                <PhPencilSimple />继续创作
              </span>
            </span>
          </span>
        </button>
        <button
          type="button"
          class="co-btn co-tool co-project-delete"
          :aria-label="'删除工程《' + card.title + '》'"
          title="删除工程"
          aria-haspopup="dialog"
          @click="emit('remove', card.id)"
        >
          <PhTrash :size="18" />
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.co-project-shelf {
  padding-block: clamp(4px, 1.5cqi, 20px);
}
.co-project-shelf .co-hero.is-empty {
  display: grid;
  justify-items: center;
  grid-template-columns: minmax(0, 1fr);
  gap: 22px;
  text-align: center;
}
.co-project-shelf .is-empty h2 {
  justify-self: start;
}
.co-project-start {
  margin-top: clamp(20px, 10vh, 86px);
  display: grid;
  justify-items: center;
  gap: 7px;
}
.co-project-start svg {
  margin-bottom: 10px;
  color: var(--co-action);
}
.co-project-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}
.co-project-item {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
.co-project-item.is-recent {
  grid-column: 1 / -1;
}
#co-short-drama .co-app .co-project-delete {
  position: absolute;
  top: 7px;
  right: 7px;
  width: 36px;
  min-height: 36px;
}
@media (pointer: coarse) {
  #co-short-drama .co-app .co-project-delete {
    width: 44px;
    min-height: 44px;
  }
}
.co-project-info > :first-child {
  max-width: calc(100% - 40px);
}
#co-short-drama .co-project-card {
  display: grid;
  grid-template-columns: 35% minmax(0, 1fr);
  border: 1px solid var(--co-line);
  border-radius: var(--co-round);
  overflow: hidden;
  background: var(--co-surface);
}
#co-short-drama .co-project-card:hover {
  background: var(--co-paper);
  border-color: color-mix(in srgb, var(--co-action) 50%, var(--co-line));
}
#co-short-drama .co-project-card.is-recent {
  grid-template-columns: 42% minmax(0, 1fr);
}
.co-project-cover {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 130px;
  font-size: 42px;
  color: #ffc1ae;
  background: radial-gradient(
    ellipse at 42% 12%,
    #584141,
    #342931 62%,
    #241f27
  );
}
.is-recent .co-project-cover {
  min-height: clamp(206px, 25cqi, 260px);
  font-size: 68px;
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
  object-position: center 28%;
}
.co-project-info {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  padding: 16px;
}
.co-project-info .co-meta {
  display: flex;
  flex-wrap: wrap;
  column-gap: 12px;
  font-variant-numeric: tabular-nums;
}
.is-recent .co-project-info {
  padding: clamp(18px, 3cqi, 34px);
  gap: 9px;
}
.co-project-name,
.co-project-summary {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font-size: 17px;
  line-height: 1.4;
}
.is-recent .co-project-name {
  font-size: clamp(21px, 2.5cqi, 27px);
}
.co-project-summary {
  color: var(--co-dim);
  font-size: 14px;
  line-height: 1.65;
}
.co-project-recent,
.co-project-continue {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--co-action);
  font-size: 13px;
}
.co-project-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: auto;
  padding-top: 9px;
  width: 100%;
  font-size: 13px;
}
.co-project-continue {
  font-size: 14px;
  font-weight: 600;
}
@container (max-width: 840px) {
  .co-project-list {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
}
@container (max-width: 560px) {
  .co-project-item.is-recent {
    --co-project-cover-height: clamp(145px, 48cqi, 232px);
  }
  #co-short-drama .co-project-card.is-recent {
    grid-template-columns: minmax(0, 1fr);
  }
  .is-recent .co-project-cover {
    min-height: var(--co-project-cover-height);
  }
  #co-short-drama .co-app .is-recent .co-project-delete {
    top: calc(var(--co-project-cover-height) + 7px);
  }
  .co-project-info {
    padding: 12px;
  }
}
</style>
