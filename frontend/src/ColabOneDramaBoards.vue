<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
} from "vue";
import {
  PhArrowsOut,
  PhCheck,
  PhDownloadSimple,
  PhImage,
  PhImages,
  PhPencilSimple,
  PhSparkle,
  PhUploadSimple,
  PhX,
} from "@phosphor-icons/vue";
import { colabOneCommand } from "./api";
import { triggerColabOneJsonDownload } from "./colabOneOutputProvenance";
import { colabOneDramaPhoto } from "./colabOneDramaStorage";
import {
  colabOneDramaRefCoverage,
  type ColabOneDramaProject,
} from "./colabOneShortDrama";
import {
  colabOneDramaApplyLanding,
  colabOneDramaApproveBoard,
  colabOneDramaBoards,
  colabOneDramaBoardTasks,
  colabOneDramaLanding,
  colabOneDramaOpeningMode,
  colabOneDramaSetBoard,
  colabOneDramaSetOpening,
  type ColabOneDramaBoardTask,
} from "./colabOneDramaBoards";
import {
  colabOneBoardFiles,
  colabOneBoardImport,
  colabOneBoardRequest,
  colabOneDrawDramaBoards,
  colabOneMissingBoards,
  type ColabOneBoardProvider,
} from "./colabOneDramaBoardQueue";

const props = defineProps<{
  project: ColabOneDramaProject;
  photos: Record<string, string>;
  register: (url: string) => string;
  initial: string;
  provider?: ColabOneBoardProvider;
  providerName: string;
  external: boolean;
  download: boolean;
  readonly: boolean;
}>();
const emit = defineEmits<{
  close: [];
  settings: [];
  checkpoint: [];
  edit: [index: number];
}>();

const dialog = ref<HTMLDialogElement>();
const single = ref<HTMLInputElement>();
const endFile = ref<HTMLInputElement>();
const ending = shallowRef<{ task: ColabOneDramaBoardTask; url: string }>();
const endingNotes = ref<Record<string, string>>({});
const multiple = ref<HTMLInputElement>();
const zoom = ref<{ src: string; title: string }>();
const picked = ref("");
const notes = ref<Record<string, string>>({});
const error = ref("");
const message = ref("");
const progress = ref("");
const stopping = ref(false);
let disposed = false;
const project = props.project;
const tasks = computed(() => colabOneDramaBoardTasks(project));
const files = computed(() => colabOneBoardFiles(tasks.value));
const selected = computed(
  () =>
    tasks.value.find((t) => t.key === picked.value) ??
    tasks.value.find((t) => t.status !== "approved") ??
    tasks.value[0],
);
const relatedSet = computed(() =>
  tasks.value.find((task) => task.key === selected.value?.setKey),
);
const item = computed(() => {
  const task = selected.value;
  if (!task) return;
  const shot = project.shots[task.index];
  const label = files.value.find((entry) => entry.task.key === task.key)?.name;
  return { task, shot, label, src: props.photos[task.image] };
});
const coverage = computed(() =>
  item.value?.task.kind === "composition"
    ? colabOneDramaRefCoverage(item.value.shot, project.roles, project)
    : undefined,
);
const landing = computed(
  () => selected.value && colabOneDramaLanding(project, selected.value),
);
const opening = computed(
  () => selected.value && colabOneDramaOpeningMode(project, selected.value),
);
const coverageLabels = computed(() =>
  coverage.value?.actors.map((a) => {
    const labels = project.roles.find((r) => r.id === a.id)?.photoLabels;
    return {
      ...a,
      pictures: a.photos.map((key, i) => ({
        key,
        label: labels?.[key] || a.name + " · 定妆 " + (i + 1),
      })),
    };
  }),
);
const imageIssue = computed(() => {
  const active = item.value;
  if (!active?.src) return "";
  const duplicate = tasks.value.find(
    (task) =>
      task.key !== active.task.key && active.src === props.photos[task.image],
  );
  if (duplicate)
    return (
      "图片与「" + duplicate.title + "」相同，请为每场和每镜选择独立图片。"
    );
  if (active.task.references.some((id) => !props.photos[id]))
    return "本图的参考素材缺失，请重新选择或上传。";
  return "";
});
const sections = computed(() => [
  {
    name: "场景母版",
    entries: files.value.filter((f) => f.task.kind === "scene"),
  },
  {
    name: "分镜构图",
    entries: files.value.filter((f) => f.task.kind === "composition"),
  },
]);
const eligible = computed(() => colabOneMissingBoards(tasks.value));
const queue = shallowRef<
  | {
      kind: "draw";
      rows: ColabOneDramaBoardTask[];
      provider: ColabOneBoardProvider;
      note: string;
    }
  | { kind: "import"; rows: { task: ColabOneDramaBoardTask; file: File }[] }
>();
const disabled = computed(
  () => props.readonly || !!progress.value || !!queue.value || !!ending.value,
);
const states = {
  missing: "缺图",
  stale: "资料已改",
  pending: "待审",
  approved: "已确认",
};
const approved = computed(
  () => tasks.value.filter((t) => t.status === "approved").length,
);

function reset() {
  error.value = "";
  message.value = "";
}
function fail(e: unknown) {
  error.value = e instanceof Error ? e.message : String(e);
}
function close() {
  if (zoom.value) zoom.value = undefined;
  else if (ending.value) ending.value = undefined;
  else if (queue.value) queue.value = undefined;
  else if (!progress.value) emit("close");
}
function focus(task: ColabOneDramaBoardTask) {
  picked.value = task.key;
  void nextTick(() => {
    dialog.value
      ?.querySelector(".co-board-entry[aria-current=true]")
      ?.scrollIntoView({ block: "nearest" });
    dialog.value?.querySelector(".co-board-inspect")?.scrollTo(0, 0);
  });
}
onMounted(() => {
  dialog.value?.showModal();
  const initial = tasks.value.find(
    (t) => t.kind === "composition" && t.shotId === props.initial,
  );
  if (initial || selected.value) focus(initial ?? selected.value);
});
onBeforeUnmount(() => {
  disposed = true;
  dialog.value?.close();
});
function enable() {
  if (disabled.value || project.boards) return;
  emit("checkpoint");
  project.boards = colabOneDramaBoards();
}
function editImage(task: ColabOneDramaBoardTask, key: string) {
  if (disabled.value) return;
  reset();
  try {
    emit("checkpoint");
    colabOneDramaSetBoard(project, task, key);
    focus(task);
    message.value = key
      ? "已载入，请检查画面后确认。"
      : "已移除，可在工作台撤销。";
  } catch (e) {
    fail(e);
  }
}
function setOpening(task: ColabOneDramaBoardTask, pin: boolean) {
  if (disabled.value || !props.photos[task.image] || imageIssue.value) return;
  reset();
  try {
    emit("checkpoint");
    colabOneDramaSetOpening(project, task, pin, props.photos);
    message.value =
      (pin ? "已将构图设为本镜首帧。" : "已恢复为构图参考。") +
      "已保留定妆选图，请复核白模和前后接戏。";
  } catch (e) {
    fail(e);
  }
}
function approve(task: ColabOneDramaBoardTask) {
  if (disabled.value || !props.photos[task.image]) return;
  if (task.status !== "approved" && imageIssue.value) return;
  reset();
  try {
    emit("checkpoint");
    const accept = task.status !== "approved";
    colabOneDramaApproveBoard(project, task, accept);
    if (!accept) return;
    const ordered = tasks.value;
    const index = ordered.findIndex((t) => t.key === task.key);
    const next = [...ordered.slice(index + 1), ...ordered.slice(0, index)].find(
      (t) => t.status === "pending" && !t.issue,
    );
    if (next) focus(next);
    message.value =
      task.title + " 已确认" + (next ? "，已定位下一张待审图。" : "。");
  } catch (e) {
    fail(e);
  }
}
function exportList() {
  if (!props.download) return;
  const names = new Map(
    files.value.map(({ name, task }) => [task.key, name + ".png"]),
  );
  const manifest = files.value.map(({ name, task }) => ({
    file: name + ".png",
    type: task.kind,
    title: task.title,
    status: task.status,
    shot: task.kind === "composition" ? task.index + 1 : undefined,
    scene_file: task.setKey && names.get(task.setKey),
    references: task.imageRoles,
    brief: JSON.parse(task.prompt),
  }));
  triggerColabOneJsonDownload(
    { project: project.title, aspect_ratio: project.format, images: manifest },
    project.title + "-制图清单.json",
  );
}
function importFiles(input: HTMLInputElement, one?: ColabOneDramaBoardTask) {
  const sources = Array.from(input.files ?? []);
  input.value = "";
  if (!sources.length || disabled.value) return;
  reset();
  try {
    const rows = one
      ? [{ task: one, file: sources[0] }]
      : colabOneBoardImport(tasks.value, sources);
    queue.value = { kind: "import", rows };
    if (one && !one.image) void confirm();
  } catch (e) {
    fail(e);
  }
}
function request(rows: ColabOneDramaBoardTask[], note = "") {
  if (disabled.value || !rows.length || !props.provider || !props.external)
    return;
  reset();
  queue.value = { kind: "draw", rows, provider: props.provider, note };
}
function inspectEnd(task: ColabOneDramaBoardTask, url: string) {
  if (!url || Object.values(props.photos).includes(url))
    throw new Error("这张图与已有素材相同，请换一张本镜独立的落幅图。");
  ending.value = { task, url };
}
async function loadEnd(input: HTMLInputElement) {
  const task = landing.value;
  const file = input.files?.[0];
  input.value = "";
  if (disabled.value || !file || !task || task.issue) return;
  reset();
  progress.value = "正在读取落幅图";
  try {
    const photo = await colabOneDramaPhoto(file);
    if (
      !disposed &&
      !stopping.value &&
      !props.readonly &&
      props.project === project
    )
      inspectEnd(task, photo.url);
  } catch (e) {
    fail(e);
  } finally {
    progress.value = "";
    stopping.value = false;
  }
}
function acceptEnd() {
  const candidate = ending.value;
  if (!candidate || props.readonly || props.project !== project) return;
  reset();
  try {
    if (landing.value?.source !== candidate.task.source)
      throw new Error("本镜资料有变，请重新核对落幅。");
    emit("checkpoint");
    colabOneDramaApplyLanding(
      project,
      candidate.task,
      props.register(candidate.url),
    );
    delete endingNotes.value[candidate.task.key];
    message.value =
      "已确认本镜收尾，已固定制图所用的定妆照。请核对首尾姿态和白模接戏。";
  } catch (e) {
    fail(e);
  } finally {
    ending.value = undefined;
  }
}
async function confirm() {
  const job = queue.value;
  if (!job || progress.value || props.readonly) return;
  const total = job.rows.length;
  let done = 0;
  let label = "";
  const active = () =>
    !disposed && !props.readonly && props.project === project;
  const isEnd = job.kind === "draw" && job.rows[0]?.landing;
  const lookup = (key: string) => {
    const task = active() && tasks.value.find((t) => t.key === key);
    return task
      ? isEnd
        ? colabOneDramaLanding(project, task)
        : task
      : undefined;
  };
  const stop = () => !active() || stopping.value;
  const start = (task: ColabOneDramaBoardTask) => {
    label = task.title;
    progress.value =
      (job.kind === "import" ? "导入" : "生成") +
      " " +
      (done + 1) +
      " / " +
      total +
      " · " +
      label;
    focus(task);
  };
  const save = (task: ColabOneDramaBoardTask, url: string) => {
    if (task.landing) {
      inspectEnd(task, url);
      done++;
      return;
    }
    if (!done) emit("checkpoint");
    colabOneDramaSetBoard(project, task, props.register(url));
    delete notes.value[task.key];
    done++;
  };
  queue.value = undefined;
  stopping.value = false;
  reset();
  try {
    if (job.kind === "import") {
      // Save plates first. Re-resolve each composition against the newly
      // imported plate, keeping every image unapproved until human review.
      for (const { task, file } of job.rows) {
        if (stop()) break;
        start(task);
        const photo = await colabOneDramaPhoto(file);
        const current = lookup(task.key);
        if (!current || current.image !== task.image)
          throw new Error("目标已变化，请重新选择文件。");
        save(current, photo.url);
      }
    } else {
      await colabOneDrawDramaBoards(job.rows, {
        current: lookup,
        stop,
        draw: async (task) => {
          start(task);
          if (props.provider !== job.provider || !props.external)
            throw new Error("图像服务已变化，请重新确认。");
          const request = colabOneBoardRequest(
            task,
            job.provider,
            project.format,
            props.photos,
            job.note,
          );
          const result = await colabOneCommand<{ image: string }>(
            "short_drama.create",
            request,
          );
          if (
            !/^data:image\/(?:jpeg|png|webp);base64,/.test(result?.image ?? "")
          )
            throw new Error("图像服务未返回可用的图片。");
          const image = new Image();
          image.src = result.image;
          try {
            await image.decode();
          } catch {
            throw new Error("返回的图片损坏，已保留原图。");
          }
          return result.image;
        },
        save,
      });
    }
    if (done && active()) {
      const first = job.kind === "draw" ? job.rows[0] : job.rows[0].task;
      focus(first);
    }
    if (isEnd) return;
    message.value =
      (done < total ? "已停止，保留 " : "已完成 ") +
      done +
      " 张，请逐张检查并确认。";
  } catch (e) {
    fail(e);
    error.value =
      label + " · " + error.value + (done ? " 已保留前 " + done + " 张。" : "");
  } finally {
    progress.value = "";
    stopping.value = false;
  }
}
let backdropPressed = false;
function onBackdropPointerdown(event: PointerEvent) {
  backdropPressed = event.target === event.currentTarget;
}
function onBackdropClick(event: MouseEvent) {
  const shouldClose = backdropPressed && event.target === event.currentTarget;
  backdropPressed = false;
  if (shouldClose) close();
}
</script>

<template>
  <dialog
    ref="dialog"
    class="co-board-dialog"
    aria-labelledby="co-board-title"
    @cancel.stop.prevent="close"
    @pointerdown="onBackdropPointerdown"
    @click="onBackdropClick"
  >
    <div class="co-board-shell">
      <header class="co-row co-between" :inert="!!ending">
        <div class="co-row">
          <h2 id="co-board-title">场景与分镜图</h2>
          <span v-if="tasks.length" class="co-meta"
            >已确认 {{ approved }} / {{ tasks.length }}</span
          >
        </div>
        <div class="co-row co-gap">
          <template v-if="tasks.length">
            <button
              v-if="download"
              type="button"
              class="co-btn co-quiet co-small"
              @click="exportList"
            >
              <PhDownloadSimple />制图清单
            </button>
            <input
              ref="multiple"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              aria-label="批量选择场景与分镜图"
              hidden
              multiple
              @change="multiple && importFiles(multiple)"
            />
            <button
              type="button"
              class="co-btn co-small"
              :disabled="disabled"
              @click="multiple?.click()"
            >
              <PhUploadSimple />批量导入
            </button>
            <button
              v-if="provider"
              type="button"
              class="co-btn co-small co-ai"
              :disabled="disabled || !eligible.length"
              @click="request(eligible)"
            >
              <PhSparkle />批量补图 · {{ eligible.length }} 张
            </button>
            <button
              v-else-if="external"
              type="button"
              class="co-btn co-small"
              :disabled="disabled"
              @click="emit('settings')"
            >
              设置图像服务
            </button>
          </template>
          <button
            type="button"
            class="co-btn co-tool"
            aria-label="关闭审图"
            :disabled="!!progress"
            @click="close"
          >
            <PhX />
          </button>
        </div>
      </header>
      <div v-if="!project.boards" class="co-board-empty">
        <PhImages />
        <h3>为这个工程启用拍前审图</h3>
        <p>
          同场共用一张无人空景，每个实拍镜头再确认一张构图。已有的手传构图可直接沿用。历史成片仍可查看，之后重新拍摄前需完成审图。
        </p>
        <button
          type="button"
          class="co-btn co-primary"
          :disabled="disabled"
          @click="enable"
        >
          启用拍前审图
        </button>
      </div>
      <div v-else-if="!tasks.length" class="co-board-empty">
        <PhImages />
        <h3>本集暂无需要审图的分镜</h3>
        <p>添加实拍镜头后会自动列出母版与构图。时间字幕卡无需制图。</p>
      </div>
      <template v-else-if="item">
        <div
          v-if="queue"
          class="co-board-banner co-row co-between"
          role="alert"
        >
          <div>
            <strong v-if="queue.kind === 'draw'"
              >用{{ providerName }}生成 {{ queue.rows.length }} 张</strong
            >
            <strong v-else
              >本地导入 {{ queue.rows.length }} 张，替换
              {{ queue.rows.filter((r) => r.task.image).length }}
              张现有图片</strong
            >
            <p v-if="queue.kind === 'draw'">
              <span v-if="queue.rows[0]?.landing"
                >{{ queue.rows[0].title }}，使用
                {{ queue.rows[0].references.length }}
                张参考图，核对后再设为尾帧。</span
              >
              将发送画面描述和所需参考图，服务可能计费。每张只请求一次，失败即停。
            </p>
            <p v-else>
              按文件名对应本集场景号和镜号。导入后逐张确认，不调用图像服务。
            </p>
            <details v-if="queue.rows.length > 1" class="co-board-confirm-list">
              <summary>核对本批明细</summary>
              <ol v-if="queue.kind === 'import'">
                <li v-for="row in queue.rows" :key="row.task.key">
                  {{ row.file.name }} · {{ row.task.title
                  }}{{ row.task.image ? "（替换）" : "" }}
                </li>
              </ol>
              <ol v-else>
                <li v-for="row in queue.rows" :key="row.key">
                  {{ row.title }} · {{ row.references.length }} 张参考{{
                    row.image ? "（重绘）" : ""
                  }}
                </li>
              </ol>
            </details>
          </div>
          <div class="co-row co-gap">
            <button
              type="button"
              class="co-btn co-small"
              @click="queue = undefined"
            >
              取消
            </button>
            <button
              type="button"
              class="co-btn co-primary co-small"
              @click="confirm"
            >
              {{ queue.kind === "draw" ? "确认生成" : "确认导入" }}
            </button>
          </div>
        </div>
        <div
          v-else-if="progress"
          class="co-board-banner co-row co-between"
          role="status"
        >
          <strong>{{ progress }}</strong>
          <button
            type="button"
            class="co-btn co-small"
            :disabled="stopping"
            @click="stopping = true"
          >
            {{ stopping ? "正在停止" : "这张完成后停止" }}
          </button>
        </div>
        <div v-else-if="error" class="co-board-banner is-error" role="alert">
          {{ error }}
        </div>
        <div
          v-else-if="message || readonly"
          class="co-board-banner"
          role="status"
        >
          {{ readonly ? "本集正在拍摄，可以查看已存图片。" : message }}
        </div>
        <div class="co-board-layout" :inert="!!ending">
          <nav aria-label="审图列表" class="co-board-tasks">
            <section v-for="section in sections" :key="section.name">
              <h3>
                {{ section.name }} <small>{{ section.entries.length }}</small>
              </h3>
              <button
                v-for="{ task, name } in section.entries"
                :key="task.key"
                type="button"
                class="co-board-entry"
                :disabled="!!queue || !!progress"
                :aria-current="task.key === item.task.key"
                :title="name + ' · ' + task.title"
                @click="
                  reset();
                  focus(task);
                "
              >
                <span class="co-board-thumb">
                  <img
                    v-if="photos[task.image]"
                    :src="photos[task.image]"
                    loading="lazy"
                    alt=""
                  />
                  <PhImage v-else />
                </span>
                <span
                  ><b>{{ task.title }}</b
                  ><small :class="'is-' + task.status">{{
                    states[task.status]
                  }}</small></span
                >
              </button>
            </section>
          </nav>
          <div class="co-board-inspect">
            <div class="co-row co-between">
              <div class="co-row co-gap">
                <h3>{{ item.task.title }}</h3>
                <span class="co-meta"
                  >{{ item.label }} · {{ project.format }}</span
                >
              </div>
              <div class="co-row co-gap">
                <button
                  v-if="relatedSet"
                  type="button"
                  class="co-btn co-small"
                  :disabled="!!queue || !!progress"
                  @click="
                    reset();
                    focus(relatedSet);
                  "
                >
                  查看本场母版
                </button>
                <button
                  type="button"
                  class="co-btn co-small co-quiet"
                  :disabled="disabled"
                  @click="emit('edit', item.task.index)"
                >
                  <PhPencilSimple />调整分镜
                </button>
              </div>
            </div>
            <div class="co-board-detail">
              <div class="co-board-art">
                <button
                  v-if="item.src"
                  type="button"
                  class="co-board-still"
                  aria-label="放大当前图片"
                  @click="zoom = { src: item.src, title: item.task.title }"
                >
                  <img :src="item.src" :alt="item.task.title" /><PhArrowsOut />
                </button>
                <div v-else class="co-board-placeholder">
                  <PhImage />
                  <strong>{{
                    item.task.kind === "scene" ? "无人场景母版" : "单镜关键构图"
                  }}</strong>
                  <span v-if="item.task.image">原图缺失，请重新上传</span>
                  <span v-else
                    >上传图片{{ provider ? "或用图像服务生成" : "" }}</span
                  >
                </div>
                <div class="co-row co-gap">
                  <input
                    ref="single"
                    type="file"
                    hidden
                    accept="image/png,image/jpeg,image/webp"
                    aria-label="选择当前场景或分镜图"
                    @change="single && importFiles(single, item.task)"
                  />
                  <button
                    type="button"
                    class="co-btn co-small"
                    :disabled="disabled"
                    @click="single?.click()"
                  >
                    <PhUploadSimple />{{
                      item.task.image ? "替换图片" : "上传图片"
                    }}
                  </button>
                  <button
                    v-if="item.task.image"
                    type="button"
                    class="co-btn co-quiet co-small"
                    :disabled="disabled"
                    @click="editImage(item.task, '')"
                  >
                    移除
                  </button>
                  <button
                    v-if="
                      item.task.usage === 'manual' &&
                      item.shot.image !== item.task.image
                    "
                    type="button"
                    class="co-btn co-small"
                    :disabled="disabled"
                    @click="editImage(item.task, item.shot.image)"
                  >
                    沿用已传构图
                  </button>
                </div>
              </div>
              <div class="co-stack">
                <div>
                  <strong>{{
                    item.task.kind === "scene" ? "场景依据" : "本镜画面"
                  }}</strong>
                  <p v-if="item.task.kind === 'scene'">
                    {{ item.shot.scene || "场景未命名" }} ·
                    {{ item.shot.setup?.lighting || project.style }}
                  </p>
                  <p v-else>
                    {{ item.shot.desc }}
                    <span class="co-meta"
                      >{{ item.shot.frame }} · {{ item.shot.camera }}</span
                    >
                  </p>
                </div>
                <div v-if="item.task.references.length">
                  <strong>制图参考</strong>
                  <div class="co-board-refs">
                    <button
                      v-for="(key, i) in item.task.references"
                      :key="i"
                      type="button"
                      :disabled="!photos[key]"
                      :title="item.task.imageRoles[i]"
                      @click="
                        zoom = {
                          src: photos[key],
                          title: item.task.imageRoles[i],
                        }
                      "
                    >
                      <img
                        v-if="photos[key]"
                        :src="photos[key]"
                        :alt="item.task.imageRoles[i]"
                      />
                      <span v-else>缺图</span>
                      <small>{{ item.task.imageRoles[i] }}</small>
                    </button>
                  </div>
                </div>
                <div class="co-board-guide">
                  <strong>参考范围</strong>
                  <p v-if="item.task.usage === 'set'">
                    确认建筑、陈设和光线，保持空景无人。确认后，同场构图可共用此图。
                  </p>
                  <p v-else-if="opening === 'opening'">
                    本图已固定为首帧。H3
                    从这张图开始，后续动作按分镜和白模展开。替换构图会保留原首帧。
                  </p>
                  <p
                    v-else-if="
                      item.shot.firstFrame &&
                      item.shot.firstFrame !== item.task.image &&
                      item.task.usage === 'preview'
                    "
                  >
                    本镜另有指定首帧，这张构图只供审图。请在分镜中核对首帧。
                  </p>
                  <p v-else-if="item.task.usage === 'preview'">
                    仅供审图。实拍按指定首尾帧或上镜实际落幅衔接，不叠加构图。
                  </p>
                  <p v-else-if="item.task.usage === 'manual'">
                    实拍优先使用原手传构图。若需换用新的审图，请先在分镜中移除原构图。
                  </p>
                  <p v-else>
                    构图供 H3
                    参考空间与光线。身份、发型和衣着取自定妆照，动作及运镜遵循调度和已确认的白模。
                  </p>
                  <p v-if="opening === 'composition'">
                    核对站坐、发型、左右手和持物。画面正好是动作开始前的一刻，才适合固定首帧。
                  </p>
                  <button
                    v-if="opening"
                    type="button"
                    class="co-btn co-small"
                    :disabled="disabled || !item.src || !!imageIssue"
                    @click="setOpening(item.task, opening === 'composition')"
                  >
                    {{
                      opening === "opening"
                        ? "恢复为构图参考"
                        : "将构图设为首帧"
                    }}
                  </button>
                </div>
                <section
                  v-if="coverage && coverage.actors.length"
                  class="co-board-guide co-board-coverage"
                >
                  <strong
                    >H3 定妆照 · {{ coverage.used }} /
                    {{ coverage.capacity }} 张</strong
                  >
                  <p v-if="coverage.risks.length">
                    {{ coverage.risks.join(" · ") }}
                  </p>
                  <p class="co-meta">
                    已扣除画面占位。按分镜和照片标签选图，请核对同一套造型。
                  </p>
                  <div
                    v-for="actor in coverageLabels"
                    :key="actor.id"
                    class="co-board-person"
                  >
                    <div class="co-row co-gap">
                      <button
                        v-for="pic in actor.pictures"
                        :key="pic.key"
                        type="button"
                        :title="pic.label"
                        :disabled="!photos[pic.key]"
                        @click="
                          zoom = { src: photos[pic.key], title: pic.label }
                        "
                      >
                        <img
                          v-if="photos[pic.key]"
                          :src="photos[pic.key]"
                          :alt="pic.label"
                        />
                        <span v-else>缺图</span>
                      </button>
                      <div>
                        <b>{{ actor.name }}</b><small>{{ actor.reason }}</small>
                      </div>
                    </div>
                    <p v-if="actor.suggestion" class="co-board-warning">
                      {{ actor.suggestion }}
                    </p>
                  </div>
                </section>
                <details
                  v-if="landing"
                  class="co-board-guide co-board-end"
                  :key="landing.key"
                  :open="
                    coverage?.risks.some((r) => /接触|手部|大幅动作/.test(r))
                  "
                >
                  <summary>补一张动作落幅</summary>
                  <p>
                    适合交接、搀扶、起身等需要明确终点的镜头。首尾将分别送给
                    H3，保留手选定妆照和接拍关系。
                  </p>
                  <p v-if="landing.issue" class="co-board-warning">
                    {{ landing.issue }}
                  </p>
                  <template v-else>
                    <input
                      ref="endFile"
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      aria-label="选择本镜动作落幅"
                      hidden
                      @change="endFile && loadEnd(endFile)"
                    />
                    <textarea
                      v-if="provider"
                      v-model="endingNotes[landing.key]"
                      rows="2"
                      class="co-board-end-note"
                      maxlength="500"
                      :disabled="disabled"
                      aria-label="落幅要求"
                      placeholder="例如右手已攥紧裙边，布料收拢，视线仍向左上方"
                    />
                    <div class="co-row co-gap">
                      <button
                        type="button"
                        class="co-btn co-small"
                        :disabled="disabled || !!imageIssue"
                        @click="endFile?.click()"
                      >
                        <PhUploadSimple />导入落幅
                      </button>
                      <button
                        v-if="provider"
                        type="button"
                        class="co-btn co-small co-ai"
                        :disabled="disabled || !!imageIssue"
                        @click="request([landing], endingNotes[landing.key])"
                      >
                        <PhSparkle />生成落幅
                      </button>
                    </div>
                  </template>
                </details>
                <p
                  v-if="item.task.issue || imageIssue"
                  class="co-board-warning"
                >
                  {{ item.task.issue || imageIssue }}
                </p>
                <p v-if="item.task.status === 'stale'" class="co-board-warning">
                  参考资料有改动，请对照新资料再决定沿用或重绘。
                </p>
                <template v-if="provider">
                  <label class="co-field">
                    <span
                      >{{ item.src ? "重绘要求" : "补充要求" }}
                      <small>选填</small></span
                    >
                    <textarea
                      v-model="notes[item.task.key]"
                      rows="2"
                      maxlength="500"
                      :disabled="disabled"
                      :placeholder="
                        item.src
                          ? '填写要求时会带上当前原图'
                          : '补充光向、陈设或画面关系'
                      "
                    />
                  </label>
                  <button
                    type="button"
                    class="co-btn co-small co-ai"
                    :disabled="disabled || !!item.task.issue"
                    @click="request([item.task], notes[item.task.key])"
                  >
                    <PhSparkle />{{ item.src ? "重绘这张" : "生成这张" }}
                  </button>
                </template>
                <button
                  v-if="item.task.status === 'stale' && item.src"
                  type="button"
                  class="co-btn"
                  :disabled="disabled || !!item.task.issue"
                  @click="editImage(item.task, item.task.image)"
                >
                  沿用原图重新送审
                </button>
                <button
                  v-else
                  type="button"
                  class="co-btn"
                  :class="{ 'co-primary': item.task.status !== 'approved' }"
                  :disabled="
                    disabled ||
                    !item.src ||
                    (item.task.status !== 'approved' &&
                      !!(item.task.issue || imageIssue))
                  "
                  @click="approve(item.task)"
                >
                  <PhCheck />{{
                    item.task.status === "approved" ? "撤销确认" : "确认这张"
                  }}
                </button>
              </div>
            </div>
          </div>
        </div>
        <footer class="co-hint">
          <b>使用本地或 Codex 图片</b>　场景按首次出现顺序命名为
          scene-01.png，分镜按实际镜号命名为 shot-01.png。支持 JPG、PNG、WebP。
          <span v-if="provider"
            >批量只补可生成的缺图和过期图，先确认母版再生成构图。</span
          >
        </footer>
      </template>
      <section
        v-if="ending && item"
        class="co-board-pair"
        aria-label="核对动作首尾"
      >
        <h3>{{ ending.task.title }}</h3>
        <p>核对发型、手指、道具归属、受力和视线。点图放大。</p>
        <div class="co-board-pictures">
          <button
            type="button"
            @click="
              zoom = { src: photos[ending.task.references[0]], title: '起幅' }
            "
          >
            <img :src="photos[ending.task.references[0]]" alt="起幅" />
            {{
              item.shot.continueFrom ? "起幅参考，接拍时沿用上镜落幅" : "起幅"
            }}
          </button>
          <button
            type="button"
            @click="zoom = { src: ending.url, title: '落幅' }"
          >
            <img :src="ending.url" alt="待确认的落幅" />落幅
          </button>
        </div>
        <p>
          确认后固定画板所用的定妆照，更新首尾状态。请再核对导演调度和白模。
        </p>
        <div class="co-row co-gap">
          <button type="button" class="co-btn" @click="ending = undefined">
            放弃这张
          </button>
          <button
            type="button"
            class="co-btn co-primary"
            :disabled="readonly"
            @click="acceptEnd"
          >
            {{ item.shot.continueFrom ? "保留接拍并确认尾帧" : "确认首尾帧" }}
          </button>
        </div>
      </section>
      <button
        v-if="zoom"
        type="button"
        class="co-board-zoom"
        aria-label="收起大图"
        @click="zoom = undefined"
      >
        <img :src="zoom.src" :alt="zoom.title" /><span
          >{{ zoom.title }} · 点击收起</span
        >
      </button>
    </div>
  </dialog>
</template>

<style>
#co-short-drama .co-app .co-board-check {
  flex: none;
  padding: 6px var(--co-edge);
  border-bottom: 1px solid var(--co-line);
  background: var(--co-surface);
  font-size: 13px;
}
</style>

<style scoped>
#co-short-drama .co-app .co-board-dialog {
  padding: 0;
  margin: auto;
  width: min(1120px, 96vw);
  max-width: 96vw;
  height: min(820px, 92dvh);
  max-height: 92dvh;
  border: 1px solid var(--co-rule);
  border-radius: var(--co-round);
  background: var(--co-bg);
  color: var(--co-ink);
  box-shadow: var(--co-card-shadow);
  overflow: hidden;
  &::backdrop {
    background: var(--co-overlay, rgb(0 0 0 / 0.56));
  }
  & .co-board-shell {
    display: flex;
    flex-direction: column;
    height: 100%;
    position: relative;
    container-type: inline-size;
  }
  & header,
  & footer,
  & .co-board-banner {
    padding: 12px 18px;
    flex: none;
    background: var(--co-surface);
    border-bottom: 1px solid var(--co-line);
  }
  & footer {
    border-top: 1px solid var(--co-line);
    border-bottom: none;
  }
  & .co-board-banner {
    background: var(--co-selected);
    color: var(--co-action);
  }
  & .co-board-banner.is-error {
    background: var(--co-danger-bg);
    color: var(--co-danger-text);
  }
  & .co-board-confirm-list {
    font-size: 12px;
    & summary {
      cursor: pointer;
    }
    & ol {
      padding-inline-start: 20px;
      max-height: 15dvh;
      overflow-y: auto;
    }
  }
  & .co-board-empty {
    display: grid;
    margin: auto;
    justify-items: center;
    gap: 12px;
    padding: 20px;
    max-width: 400px;
    & > svg {
      font-size: 44px;
      color: var(--co-muted);
    }
  }
  & .co-board-layout {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: minmax(172px, 22%) 1fr;
  }
  & .co-board-tasks {
    overflow-y: auto;
    padding: 0 9px 14px;
    border-right: 1px solid var(--co-line);
    background: var(--co-surface);
    & h3 {
      padding: 14px 7px 6px;
      font-size: 13px;
    }
    & h3 small {
      color: var(--co-muted);
      margin-inline-start: 5px;
    }
  }
  & .co-board-entry {
    width: 100%;
    display: flex;
    align-items: center;
    padding: 7px;
    gap: 10px;
    border-radius: 8px;
    border: 1px solid transparent;
    & b,
    & small {
      display: block;
      white-space: nowrap;
      text-overflow: ellipsis;
      overflow: hidden;
    }
    & b {
      font-size: 13px;
    }
    & small {
      color: var(--co-muted);
    }
    &:hover {
      background: var(--co-soft-hover);
    }
    &[aria-current="true"] {
      background: var(--co-selected);
      border-color: var(--co-accent);
    }
    & .is-approved {
      color: var(--co-success-text);
    }
    & .is-pending {
      color: var(--co-action);
    }
    & .is-stale {
      color: var(--co-warning-text);
    }
  }
  & .co-board-thumb {
    display: grid;
    place-items: center;
    flex: none;
    width: 34px;
    height: 42px;
    border-radius: 5px;
    color: var(--co-muted);
    background: var(--co-paper);
    overflow: hidden;
    & img {
      width: 100%;
      height: 42px;
      object-fit: cover;
    }
  }
  & .co-board-inspect {
    padding: 18px;
    overflow-y: auto;
  }
  & .co-board-detail {
    display: grid;
    grid-template-columns: 1.25fr 1fr;
    gap: 18px;
    margin-top: 12px;
    & strong {
      font-size: 13px;
    }
    & p {
      margin-top: 3px;
    }
    & .co-board-warning {
      color: var(--co-warning-text);
    }
  }
  & .co-board-art {
    align-self: start;
    position: sticky;
    top: 0;
    & .co-row {
      margin-top: 10px;
    }
  }
  & .co-board-still,
  & .co-board-placeholder {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 6px;
    border-radius: 10px;
    width: 100%;
    height: clamp(220px, 52dvh, 530px);
    overflow: hidden;
  }
  & .co-board-still {
    background: var(--co-cinema);
    cursor: zoom-in;
    & img {
      width: 100%;
      height: 100%;
      object-fit: contain;
    }
    & svg {
      position: absolute;
      right: 10px;
      bottom: 10px;
      color: white;
      font-size: 18px;
    }
  }
  & .co-board-placeholder {
    color: var(--co-muted);
    background: var(--co-paper);
    border: 1px dashed var(--co-rule);
    font-size: 12px;
    & svg {
      font-size: 32px;
      margin-bottom: 3px;
    }
  }
  & .co-board-guide {
    background: var(--co-surface);
    border-radius: 8px;
    padding: 10px 12px;
  }
  & .co-board-person {
    border-top: 1px solid var(--co-line);
    margin-top: 8px;
    padding-top: 8px;
    & img {
      display: block;
      width: 38px;
      height: 50px;
      object-fit: cover;
      border-radius: 4px;
      cursor: zoom-in;
    }
    & small {
      display: block;
      font-size: 11px;
    }
  }
  & .co-board-end {
    & summary {
      cursor: pointer;
      font-weight: 600;
    }
    & .co-row {
      margin-top: 8px;
    }
    & textarea {
      width: 100%;
      margin-top: 8px;
      resize: vertical;
    }
  }
  & .co-board-pair {
    position: absolute;
    inset: 0;
    z-index: 1;
    padding: 20px;
    display: flex;
    flex-direction: column;
    align-items: center;
    background: var(--co-bg);
    gap: 10px;
    overflow: auto;
    text-align: center;
    & .co-board-pictures {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      width: 100%;
      gap: 12px;
      flex: 1;
      min-height: 185px;
      grid-template-rows: minmax(0, 1fr);
      & button {
        cursor: zoom-in;
        min-height: 0;
      }
      & img {
        width: 100%;
        height: calc(100% - 40px);
        display: block;
        object-fit: contain;
      }
    }
  }
  & .co-board-refs {
    display: flex;
    gap: 7px;
    overflow-x: auto;
    margin-top: 6px;
    & button {
      flex: none;
      width: 76px;
      cursor: zoom-in;
    }
    & img {
      width: 76px;
      height: 78px;
      border-radius: 6px;
      object-fit: cover;
    }
    & small {
      display: block;
      font-size: 11px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
  }
  & .co-board-zoom {
    position: absolute;
    inset: 0;
    z-index: 2;
    background: var(--co-cinema);
    cursor: zoom-out;
    text-align: center;
    color: white;
    & img {
      width: 100%;
      height: calc(100% - 50px);
      display: block;
      object-fit: contain;
    }
  }
  @container (max-width: 795px) {
    & .co-board-detail {
      display: flex;
      flex-direction: column;
    }
    & .co-board-art {
      width: 100%;
      position: static;
    }
    & .co-board-still,
    & .co-board-placeholder {
      height: 35dvh;
    }
  }
  @container (max-width: 570px) {
    & header,
    & footer,
    & .co-board-inspect,
    & .co-board-banner {
      padding: 8px 10px;
    }
    & .co-board-layout {
      display: flex;
      flex-direction: column;
    }
    & .co-board-tasks,
    & .co-board-tasks section {
      display: flex;
      flex: none;
    }
    & .co-board-tasks {
      overflow-x: auto;
      padding: 4px;
      border-bottom: 1px solid var(--co-line);
    }
    & .co-board-entry {
      width: 148px;
      flex: none;
    }
    & .co-board-tasks h3 {
      writing-mode: vertical-rl;
      padding: 0 5px;
      font-size: 11px;
    }
    & .co-board-tasks small {
      display: none;
    }
    & .co-board-entry small {
      display: block;
    }
  }
}
</style>
