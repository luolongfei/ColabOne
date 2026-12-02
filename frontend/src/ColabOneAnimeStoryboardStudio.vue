<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Checkbox as ACheckbox,
  Input as AInput,
  InputNumber as AInputNumber,
  Modal as AModal,
  Popconfirm as APopconfirm,
  Select as ASelect,
  SelectOption as ASelectOption,
  Switch as ASwitch,
  Tag as ATag,
} from "ant-design-vue";
import {
  PhArrowDown,
  PhArrowUp,
  PhCopy,
  PhFilmSlate,
  PhFloppyDisk,
  PhHardDrives,
  PhImage,
  PhMagicWand,
  PhMusicNotes,
  PhPencilSimple,
  PhPlay,
  PhPlus,
  PhSparkle,
  PhTrash,
  PhUploadSimple,
  PhUserFocus,
} from "@phosphor-icons/vue";
import {
  colabOneAnimeDirectorBreakdown,
  colabOneClearAnimeCache,
  colabOneDeleteAnimeProject,
  colabOneEditAnimeKeyframe,
  colabOneGenerateAnimeKeyframe,
  colabOneGetAnimeCacheStatus,
  colabOneGetAnimeCastImage,
  colabOneGetAnimeCastVoiceAudio,
  colabOneGetAnimeProject,
  colabOneListAnimeCast,
  colabOneListAnimeProjects,
  colabOneSaveAnimeProject,
} from "./api";
import { t } from "./i18n";
import ColabOneAudioLibraryModal, {
  type ColabOnePickedAudioAsset,
} from "./ColabOneAudioLibraryModal.vue";
import type {
  ColabOneAnimeCacheGroup,
  ColabOneAnimeCastRecord,
  ColabOneAnimeDialogueLine,
  ColabOneAnimeProjectRecord,
  ColabOneAnimeShotSpec,
  ColabOneAnimeShotType,
  ComfyTtsEngineSpec,
} from "./types";

const props = defineProps<{
  open: boolean;
  gpuReady: boolean;
  ttsEngines: ComfyTtsEngineSpec[];
  shareMode?: boolean;
  allowGpuUse?: boolean;
  allowExternalApi?: boolean;
}>();

const emit = defineEmits<{
  "update:open": [boolean];
  "open-cast": [];
  "submit-episode": [episodePayload: Record<string, unknown>];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
}>();

const castItems = ref<ColabOneAnimeCastRecord[]>([]);
const projectList = ref<ColabOneAnimeProjectRecord[]>([]);
const selectedProjectId = ref("");

const loadingProjects = ref(false);
const savingProject = ref(false);
const directorLoading = ref(false);
const batchKfLoading = ref(false);
const shotBusyMap = ref<Record<string, boolean>>({});
const submitting = ref(false);

// AI Director controls
const directorShotCount = ref(6);
const directorLanguage = ref<"bilingual_zh_ja" | "zh" | "ja">("bilingual_zh_ja");
const directorProvider = ref<"auto" | "openai" | "volcengine" | "offline">(
  props.allowExternalApi === false ? "offline" : "auto",
);
const directorCollapsed = ref(false);
const externalApiDisabled = computed(() => props.allowExternalApi === false);
watch(externalApiDisabled, (disabled) => {
  if (disabled && (directorProvider.value === "openai" || directorProvider.value === "volcengine")) {
    directorProvider.value = "offline";
  }
});

// Qwen-Edit surgical refinement modal state
const editModalOpen = ref(false);
const editModalShotIdx = ref(-1);
const editModalTargetSlot = ref<"start" | "end">("start");
const editModalInstruction = ref("");
const editModalRunning = ref(false);

// Remote model cache manager modal state
const cacheModalOpen = ref(false);
const cacheLoading = ref(false);
const cacheClearing = ref(false);
const cacheGroups = ref<ColabOneAnimeCacheGroup[]>([]);
const selectedCacheGroups = ref<string[]>([]);

const previewImageUrl = ref("");
const kfUploadInputRef = ref<HTMLInputElement | null>(null);
const kfUploadTarget = ref<{ shotIdx: number; slot: "start" | "end" } | null>(null);
const bgmUploadInputRef = ref<HTMLInputElement | null>(null);
const audioLibPickerOpen = ref(false);
const audioLibPickerCategory = ref<"bgm" | "sfx" | "voice_clone">("bgm");
const audioLibTargetShotIdx = ref<number>(-1);

function openAudioLibraryForBgm() {
  audioLibPickerCategory.value = "bgm";
  audioLibTargetShotIdx.value = -1;
  audioLibPickerOpen.value = true;
}

function openAudioLibraryForShotSfx(shotIdx: number) {
  audioLibPickerCategory.value = "sfx";
  audioLibTargetShotIdx.value = shotIdx;
  audioLibPickerOpen.value = true;
}

function handlePickedAudioLibraryAsset(picked: ColabOnePickedAudioAsset) {
  if (audioLibPickerCategory.value === "bgm") {
    if (project.value.scenes[0]) {
      project.value.scenes[0].bgm_mode = "custom_audio";
      project.value.scenes[0].bgm_audio = picked.data_url;
      project.value.scenes[0].bgm_filename =
        picked.filename || `${picked.item.name}.wav`;
    }
  } else if (
    audioLibPickerCategory.value === "sfx" &&
    audioLibTargetShotIdx.value >= 0
  ) {
    const shot = project.value.shots[audioLibTargetShotIdx.value];
    if (shot) {
      shot.custom_sfx_audio = picked.data_url;
      shot.custom_sfx_filename = picked.filename || `${picked.item.name}.wav`;
    }
  }
  emit(
    "notify",
    t("audioLib.pickedAppliedToast", { name: picked.item.name }),
    "success",
  );
}
const sfxUploadInputRef = ref<HTMLInputElement | null>(null);
const sfxUploadShotIdx = ref(-1);

const canUseGpu = computed(
  () => props.gpuReady && props.allowGpuUse !== false,
);

const characterCast = computed(() =>
  castItems.value.filter((c) => (c.category || "character") === "character"),
);
const sceneCast = computed(() =>
  castItems.value.filter((c) => c.category === "scene"),
);

const proceduralSfxOptions = [
  { id: "whoosh", label: "疾风转场" },
  { id: "sparkle", label: "星光闪耀" },
  { id: "impact_heavy", label: "重击冲击" },
  { id: "heartbeat", label: "紧张心跳" },
  { id: "suspense_boom", label: "悬疑低音" },
];

const shotTypeOptions: Array<{ value: ColabOneAnimeShotType; label: string }> = [
  { value: "talking_single", label: "单人对白（Wan2.2-S2V）" },
  { value: "talking_dual", label: "双人对手戏（InfiniteTalk-Multi）" },
  { value: "action_i2v", label: "动作/氛围（AniSora V3.2）" },
  { value: "action_flf2v", label: "首尾帧控制（Wan2.2 FLF2V）" },
  { value: "establishing", label: "空镜转场（AniSora V3.2）" },
  { value: "parallax_25d", label: "2.5D 漫剧轻动态视差" },
];

function nextUniqueShotId(shots: ColabOneAnimeShotSpec[]): string {
  const used = new Set(shots.map((s) => String(s.shot_id || "").trim()));
  let idx = 1;
  while (used.has(`shot_${String(idx).padStart(2, "0")}`)) {
    idx += 1;
  }
  return `shot_${String(idx).padStart(2, "0")}`;
}

function sanitizeSafeSlug(raw: unknown, fallback: string): string {
  const cleaned = String(raw || "")
    .trim()
    .replace(/[^a-zA-Z0-9_-]+/g, "_")
    .replace(/^[_-]+|[_-]+$/g, "")
    .slice(0, 64);
  return cleaned || fallback;
}

function createEmptyShot(
  index: number,
  sceneId = "scene_1",
  shotId?: string,
): ColabOneAnimeShotSpec {
  return {
    shot_id: shotId || `shot_${String(index + 1).padStart(2, "0")}`,
    scene_id: sceneId,
    title: `镜头 ${index + 1}`,
    shot_type: "talking_single",
    video_engine_override: "auto",
    cast_ids: [],
    scene_cast_id: "",
    start_keyframe: "",
    end_keyframe: "",
    visual_prompt: "",
    camera_motion: "slow_push_in",
    duration_seconds: 4.0,
    dialogues: [],
    sfx_prompt: "",
    anime_sfx_tags: [],
    seed: 202601 + index * 37,
  };
}

function createDefaultProject(): ColabOneAnimeProjectRecord {
  return {
    id: "",
    title: "第一话 · 2D 动漫新剧集",
    story_outline: "",
    anime_style: "jp_cel",
    aspect_ratio: "16:9",
    target_fps: 24,
    keyframe_engine: "qwen21",
    video_engine: "wan_hybrid",
    precision_mode: "auto",
    sfx_engine: "auto",
    upscale_mode: "anime_2x_sharp",
    deflicker_enabled: true,
    subtitle_mode: "bilingual_zh_ja",
    subtitle_burn_in: true,
    export_stems_pack: true,
    scenes: [
      {
        scene_id: "scene_1",
        title: "主场景",
        bgm_mode: "ace_step_1_5",
        bgm_prompt:
          "emotional Japanese anime soundtrack, solo piano and warm strings, instrumental, no vocals",
        bgm_bpm: 96,
        bgm_seed: 1024,
      },
    ],
    shots: [createEmptyShot(0, "scene_1")],
  };
}

const project = ref<ColabOneAnimeProjectRecord>(createDefaultProject());

const totalEstimatedSeconds = computed(() =>
  project.value.shots.reduce(
    (sum, s) => sum + Math.max(1.5, Number(s.duration_seconds) || 4),
    0,
  ),
);

function formatBytesGB(bytes: number): string {
  const b = Number(bytes) || 0;
  if (b <= 0) return "0 MB";
  if (b >= 1024 * 1024 * 1024) {
    return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }
  return `${(b / (1024 * 1024)).toFixed(0)} MB`;
}

async function refreshWorkspaceData() {
  loadingProjects.value = true;
  try {
    const [casts, projs] = await Promise.all([
      colabOneListAnimeCast(),
      colabOneListAnimeProjects(),
    ]);
    castItems.value = casts;
    projectList.value = projs;
    if (selectedProjectId.value) {
      const stillExists = projs.some((p) => p.id === selectedProjectId.value);
      if (!stillExists) {
        selectedProjectId.value = "";
      }
    }
    if (!selectedProjectId.value && projs.length > 0 && !project.value.id) {
      await loadProjectById(projs[0].id);
    }
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "加载动漫分镜工作台数据失败",
      "error",
    );
  } finally {
    loadingProjects.value = false;
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (isOpen) {
      await refreshWorkspaceData();
    }
  },
);

async function loadProjectById(id: string) {
  if (!id) {
    selectedProjectId.value = "";
    project.value = createDefaultProject();
    return;
  }
  try {
    const res = await colabOneGetAnimeProject(id);
    if (res?.project) {
      const p = res.project;
      if (!Array.isArray(p.scenes) || p.scenes.length === 0) {
        p.scenes = createDefaultProject().scenes;
      }
      if (!Array.isArray(p.shots) || p.shots.length === 0) {
        p.shots = [createEmptyShot(0, p.scenes[0].scene_id)];
      }
      project.value = p;
      selectedProjectId.value = p.id;
    }
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "打开剧集失败", "error");
  }
}

function handleNewProject() {
  selectedProjectId.value = "";
  project.value = createDefaultProject();
}

async function handleSaveProject(silent = false): Promise<ColabOneAnimeProjectRecord | null> {
  savingProject.value = true;
  try {
    const res = await colabOneSaveAnimeProject(project.value);
    if (Array.isArray(res?.items)) {
      projectList.value = res.items;
    }
    if (res?.project) {
      project.value = res.project;
      selectedProjectId.value = res.project.id;
    }
    if (!silent) {
      emit("notify", `已保存剧集「${project.value.title}」`, "success");
    }
    return project.value;
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "保存剧集失败", "error");
    return null;
  } finally {
    savingProject.value = false;
  }
}

async function handleDeleteCurrentProject() {
  if (!project.value.id) return;
  try {
    const res = await colabOneDeleteAnimeProject(project.value.id);
    if (Array.isArray(res?.items)) {
      projectList.value = res.items;
    }
    handleNewProject();
    emit("notify", "已删除该剧集工程", "info");
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "删除剧集失败", "error");
  }
}

async function handleDirectorBreakdown() {
  const outline = (project.value.story_outline || "").trim();
  if (!outline) {
    emit("notify", "请先输入故事梗概、小说片段或分场剧本", "warning");
    return;
  }
  directorLoading.value = true;
  try {
    const res = await colabOneAnimeDirectorBreakdown({
      story: outline,
      anime_style: project.value.anime_style,
      aspect_ratio: project.value.aspect_ratio,
      language: directorLanguage.value,
      shot_count: directorShotCount.value,
      provider: directorProvider.value,
      cast: characterCast.value.map((c) => ({
        id: c.id,
        name: c.name,
        appearance_prompt_zh: c.appearance_prompt_zh || "",
      })),
    });
    if (res?.title) {
      project.value.title = res.title;
    }
    if (Array.isArray(res?.scenes) && res.scenes.length > 0) {
      project.value.scenes = res.scenes.map((sc, i) => ({
        scene_id: sc.scene_id || `scene_${i + 1}`,
        title: sc.title || `场景 ${i + 1}`,
        bgm_mode: sc.bgm_mode || "ace_step_1_5",
        bgm_prompt:
          sc.bgm_prompt ||
          "emotional anime soundtrack, piano and strings, instrumental, no vocals",
        bgm_bpm: Number(sc.bgm_bpm) || 96,
        bgm_seed: Number(sc.bgm_seed) || 1024 + i * 17,
      }));
    }
    if (Array.isArray(res?.shots) && res.shots.length > 0) {
      const defSceneId = project.value.scenes[0]?.scene_id || "scene_1";
      project.value.shots = res.shots.map((sh, idx) => {
        const castIds = Array.isArray(sh.cast_ids) ? sh.cast_ids : [];
        const dialogues: ColabOneAnimeDialogueLine[] = Array.isArray(sh.dialogues)
          ? sh.dialogues.map((d) => {
              const matchedCast = castItems.value.find(
                (c) => c.id === d.speaker_id || c.name === d.speaker_name,
              );
              return {
                speaker_id: d.speaker_id || matchedCast?.id || "lead",
                speaker_name: d.speaker_name || matchedCast?.name || "主角",
                text_primary: d.text_primary || "",
                text_secondary: d.text_secondary || "",
                language: d.language || matchedCast?.voice_language || "zh",
                tts_engine: d.tts_engine || matchedCast?.tts_engine || "indextts2",
                voice_preset:
                  d.voice_preset || matchedCast?.voice_preset || "anime_zh_shonen",
                voice_prompt: d.voice_prompt || matchedCast?.voice_prompt || "",
                emotion_prompt: d.emotion_prompt || "",
              };
            })
          : [];
        return {
          shot_id: sh.shot_id || `shot_${String(idx + 1).padStart(2, "0")}`,
          scene_id: sh.scene_id || defSceneId,
          title: sh.title || `镜头 ${idx + 1}`,
          shot_type: (sh.shot_type || "talking_single") as ColabOneAnimeShotType,
          video_engine_override: sh.video_engine_override || "auto",
          cast_ids: castIds,
          scene_cast_id: sh.scene_cast_id || "",
          start_keyframe: sh.start_keyframe || "",
          end_keyframe: sh.end_keyframe || "",
          visual_prompt: sh.visual_prompt || "",
          camera_motion: sh.camera_motion || "slow_push_in",
          duration_seconds: Number(sh.duration_seconds) || 4.0,
          dialogues,
          sfx_prompt: sh.sfx_prompt || "",
          anime_sfx_tags: Array.isArray(sh.anime_sfx_tags) ? sh.anime_sfx_tags : [],
          seed: Number(sh.seed) || 202601 + idx * 37,
        };
      });
    }
    directorCollapsed.value = true;
    emit(
      "notify",
      `AI 导演（${res.provider}/${res.model}）已拆解出 ${project.value.shots.length} 个分镜`,
      "success",
    );
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : "AI 导演拆解剧本失败",
      "error",
    );
  } finally {
    directorLoading.value = false;
  }
}

async function collectShotCharacterRefDataUrls(shot: ColabOneAnimeShotSpec): Promise<string[]> {
  const urls: string[] = [];
  for (const cid of shot.cast_ids || []) {
    const rec = castItems.value.find((c) => c.id === cid);
    if (!rec) continue;
    for (const img of (rec.images || []).slice(0, 3)) {
      const fname = img.filename || img.id;
      if (img.data_url) {
        urls.push(img.data_url);
      } else if (rec.id && fname) {
        try {
          const res = await colabOneGetAnimeCastImage(rec.id, fname);
          if (res?.data_url) urls.push(res.data_url);
        } catch {
          // ignore
        }
      }
    }
  }
  return urls.slice(0, 8);
}

async function resolveShotSceneRefDataUrl(shot: ColabOneAnimeShotSpec): Promise<string> {
  if (shot.scene_image && shot.scene_image.startsWith("data:")) {
    return shot.scene_image;
  }
  const matchingScene = (project.value.scenes || []).find(
    (sc) => sc.scene_id === shot.scene_id,
  );
  const scId =
    shot.scene_cast_id ||
    matchingScene?.location_cast_id ||
    project.value.scenes[0]?.location_cast_id ||
    "";
  if (!scId) return "";
  const scRec = castItems.value.find((c) => c.id === scId);
  const firstImg = scRec?.images?.[0];
  const fname = firstImg?.filename || firstImg?.id || "";
  if (scRec && fname) {
    try {
      const res = await colabOneGetAnimeCastImage(scRec.id, fname);
      if (res?.data_url) return res.data_url;
    } catch {
      // ignore
    }
  }
  return "";
}

async function collectCastReferenceDataUrls(shot: ColabOneAnimeShotSpec): Promise<string[]> {
  const charRefs = await collectShotCharacterRefDataUrls(shot);
  const sceneRef = await resolveShotSceneRefDataUrl(shot);
  return (sceneRef ? [...charRefs, sceneRef] : charRefs).slice(0, 10);
}

async function handleGenerateShotKeyframe(
  shotIdx: number,
  slot: "start" | "end" = "start",
): Promise<boolean> {
  if (!canUseGpu.value) {
    emit("notify", t("anime.gpuRequiredHint"), "warning");
    return false;
  }
  const shot = project.value.shots[shotIdx];
  if (!shot) return false;
  const prompt = (shot.visual_prompt || shot.title || "").trim();
  if (!prompt) {
    emit("notify", "请先填写该镜头的画面视觉提示词", "warning");
    return false;
  }
  shotBusyMap.value = { ...shotBusyMap.value, [shot.shot_id]: true };
  try {
    const refs = await collectCastReferenceDataUrls(shot);
    const res = await colabOneGenerateAnimeKeyframe({
      shot_id: shot.shot_id,
      engine: project.value.keyframe_engine || "qwen21",
      anime_style: project.value.anime_style,
      aspect_ratio: project.value.aspect_ratio,
      precision_mode: project.value.precision_mode,
      prompt:
        slot === "end"
          ? `${prompt}, final ending pose after action completes`
          : prompt,
      reference_images:
        slot === "end" && shot.start_keyframe
          ? [shot.start_keyframe, ...refs].slice(0, 10)
          : refs,
      seed: slot === "end" ? (shot.seed || 202601) + 99 : shot.seed || 202601,
    });
    if (res?.data_url) {
      if (slot === "end") {
        shot.end_keyframe = res.data_url;
      } else {
        shot.start_keyframe = res.data_url;
      }
      emit("notify", `分镜 ${shot.shot_id} 关键帧已生成`, "success");
      return true;
    }
    return false;
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : `分镜 ${shot.shot_id} 关键帧生成失败`,
      "error",
    );
    return false;
  } finally {
    shotBusyMap.value = { ...shotBusyMap.value, [shot.shot_id]: false };
  }
}

async function handleBatchGenerateMissingKeyframes() {
  if (!canUseGpu.value) {
    emit("notify", t("anime.gpuRequiredHint"), "warning");
    return;
  }
  const targets = project.value.shots
    .map((s, idx) => ({ s, idx }))
    .filter(({ s }) => !s.start_keyframe && (s.visual_prompt || "").trim());
  if (!targets.length) {
    emit("notify", "所有分镜已有关键帧（或缺少视觉提示词）", "info");
    return;
  }
  batchKfLoading.value = true;
  let succeeded = 0;
  try {
    for (const { idx } of targets) {
      if (await handleGenerateShotKeyframe(idx, "start")) {
        succeeded += 1;
      }
    }
    if (succeeded === targets.length) {
      emit("notify", `已完成 ${succeeded} 个分镜的关键帧批量生成`, "success");
    } else if (succeeded > 0) {
      emit("notify", `已完成 ${succeeded}/${targets.length} 个分镜关键帧生成`, "warning");
    }
  } finally {
    batchKfLoading.value = false;
  }
}

function openSurgicalEditModal(shotIdx: number, slot: "start" | "end") {
  const shot = project.value.shots[shotIdx];
  if (!shot || !shot.start_keyframe) {
    emit("notify", "请先生成或上传该镜头的首帧关键帧后再进行局部精修", "warning");
    return;
  }
  editModalShotIdx.value = shotIdx;
  editModalTargetSlot.value = slot;
  editModalInstruction.value =
    slot === "end"
      ? "保持同一角色与背景，将角色姿势调整为挥剑完成后的收势动作，飘落花瓣与动态风效"
      : "保持同一角色服装与背景，把人物表情改成震惊张口，并加上经典动漫额头汗滴";
  editModalOpen.value = true;
}

async function handleRunSurgicalEdit() {
  if (!canUseGpu.value) {
    emit("notify", t("anime.gpuRequiredHint"), "warning");
    return;
  }
  const shot = project.value.shots[editModalShotIdx.value];
  if (!shot || !shot.start_keyframe) return;
  const instr = editModalInstruction.value.trim();
  if (!instr) {
    emit("notify", "请输入局部精修指令", "warning");
    return;
  }
  editModalRunning.value = true;
  try {
    const refs = await collectCastReferenceDataUrls(shot);
    const res = await colabOneEditAnimeKeyframe({
      shot_id: shot.shot_id,
      anime_style: project.value.anime_style,
      aspect_ratio: project.value.aspect_ratio,
      precision_mode: project.value.precision_mode,
      source_image: shot.start_keyframe,
      reference_images: refs.slice(0, 2),
      instruction: instr,
      seed: (shot.seed || 202601) + 51,
    });
    if (res?.data_url) {
      if (editModalTargetSlot.value === "end") {
        shot.end_keyframe = res.data_url;
      } else {
        shot.start_keyframe = res.data_url;
      }
      editModalOpen.value = false;
      emit("notify", "Qwen-Image-Edit 2511 局部精修完成", "success");
    }
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "局部精修失败", "error");
  } finally {
    editModalRunning.value = false;
  }
}

function addShot() {
  if (project.value.shots.length >= 64) {
    emit("notify", "单个剧集最多支持 64 个分镜", "warning");
    return;
  }
  const defSceneId = project.value.scenes[0]?.scene_id || "scene_1";
  const nextId = nextUniqueShotId(project.value.shots);
  project.value.shots.push(createEmptyShot(project.value.shots.length, defSceneId, nextId));
}

function duplicateShot(idx: number) {
  if (project.value.shots.length >= 64) {
    emit("notify", "单个剧集最多支持 64 个分镜", "warning");
    return;
  }
  const src = project.value.shots[idx];
  if (!src) return;
  const clone: ColabOneAnimeShotSpec = JSON.parse(JSON.stringify(src));
  clone.shot_id = nextUniqueShotId(project.value.shots);
  clone.title = `${src.title || "镜头"} (副本)`;
  clone.seed = (src.seed || 202601) + 101;
  project.value.shots.splice(idx + 1, 0, clone);
}

function moveShot(idx: number, delta: -1 | 1) {
  const next = idx + delta;
  if (next < 0 || next >= project.value.shots.length) return;
  const [item] = project.value.shots.splice(idx, 1);
  project.value.shots.splice(next, 0, item);
}

function removeShot(idx: number) {
  if (project.value.shots.length <= 1) {
    emit("notify", "剧集至少需要保留 1 个分镜", "warning");
    return;
  }
  project.value.shots.splice(idx, 1);
}

function addDialogueLine(shot: ColabOneAnimeShotSpec) {
  if ((shot.dialogues || []).length >= 4) {
    emit("notify", "单个分镜最多添加 4 条角色对白", "warning");
    return;
  }
  const preferredCast =
    castItems.value.find((c) => (shot.cast_ids || []).includes(c.id)) ||
    characterCast.value[0];
  shot.dialogues.push({
    speaker_id: preferredCast?.id || `spk_${shot.dialogues.length + 1}`,
    speaker_name: preferredCast?.name || `角色 ${shot.dialogues.length + 1}`,
    text_primary: "",
    text_secondary: "",
    language: preferredCast?.voice_language || "zh",
    tts_engine: preferredCast?.tts_engine || "indextts2",
    voice_preset: preferredCast?.voice_preset || "anime_zh_shonen",
    voice_prompt: preferredCast?.voice_prompt || "",
    emotion_prompt: "",
  });
  if (shot.dialogues.length >= 2 && shot.shot_type === "talking_single") {
    shot.shot_type = "talking_dual";
  }
}

function onDialogueSpeakerChange(line: ColabOneAnimeDialogueLine, castId: string) {
  const rec = castItems.value.find((c) => c.id === castId);
  if (!rec) return;
  line.speaker_id = rec.id;
  line.speaker_name = rec.name;
  if (rec.tts_engine) line.tts_engine = rec.tts_engine;
  if (rec.voice_preset) line.voice_preset = rec.voice_preset;
  if (rec.voice_language) line.language = rec.voice_language;
  if (rec.voice_prompt) line.voice_prompt = rec.voice_prompt;
}

function toggleSfxTag(shot: ColabOneAnimeShotSpec, tagId: string) {
  const list = Array.isArray(shot.anime_sfx_tags) ? [...shot.anime_sfx_tags] : [];
  const idx = list.indexOf(tagId);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(tagId);
  }
  shot.anime_sfx_tags = list;
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("读取本地文件失败"));
    reader.readAsDataURL(file);
  });
}

function triggerKeyframeUpload(shotIdx: number, slot: "start" | "end") {
  kfUploadTarget.value = { shotIdx, slot };
  kfUploadInputRef.value?.click();
}

async function onKeyframeUploadChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  const target = kfUploadTarget.value;
  kfUploadTarget.value = null;
  if (!file || !target) return;
  try {
    const url = await readFileAsDataUrl(file);
    const shot = project.value.shots[target.shotIdx];
    if (shot) {
      if (target.slot === "end") {
        shot.end_keyframe = url;
      } else {
        shot.start_keyframe = url;
      }
    }
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "上传关键帧失败", "error");
  }
}

async function onCustomBgmUploadChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || !project.value.scenes[0]) return;
  try {
    project.value.scenes[0].bgm_audio = await readFileAsDataUrl(file);
    project.value.scenes[0].bgm_filename = file.name;
    project.value.scenes[0].bgm_mode = "custom_audio";
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "读取自定义 BGM 失败", "error");
  }
}

function triggerSfxUpload(shotIdx: number) {
  sfxUploadShotIdx.value = shotIdx;
  sfxUploadInputRef.value?.click();
}

async function onCustomSfxUploadChange(evt: Event) {
  const input = evt.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  const shot = project.value.shots[sfxUploadShotIdx.value];
  sfxUploadShotIdx.value = -1;
  if (!file || !shot) return;
  try {
    shot.custom_sfx_audio = await readFileAsDataUrl(file);
    shot.custom_sfx_filename = file.name;
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "读取自定义音效失败", "error");
  }
}

async function openCacheManager() {
  cacheModalOpen.value = true;
  if (!canUseGpu.value) {
    cacheGroups.value = [];
    return;
  }
  cacheLoading.value = true;
  selectedCacheGroups.value = [];
  try {
    const res = await colabOneGetAnimeCacheStatus();
    cacheGroups.value = res.groups || [];
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "获取远端模型缓存失败", "error");
  } finally {
    cacheLoading.value = false;
  }
}

async function handleClearSelectedCache() {
  if (!selectedCacheGroups.value.length) return;
  cacheClearing.value = true;
  try {
    const res = await colabOneClearAnimeCache(selectedCacheGroups.value);
    emit(
      "notify",
      `已清理 ${res.removed_files} 个远端模型文件，释放 ${formatBytesGB(res.freed_bytes)} 空间`,
      "success",
    );
    await openCacheManager();
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "清理缓存失败", "error");
  } finally {
    cacheClearing.value = false;
  }
}

async function handleSyncAndRenderEpisode() {
  if (!project.value.shots.length) {
    emit("notify", "请至少添加 1 个分镜", "warning");
    return;
  }
  submitting.value = true;
  try {
    const saved = await handleSaveProject(true);
    const baseProj = saved || project.value;

    // Build strictly schema-whitelisted scenes & shots matching ColabOneAnimeEpisodeSpec (extra="forbid").
    const rawScenes = Array.isArray(baseProj.scenes) && baseProj.scenes.length > 0
      ? baseProj.scenes
      : createDefaultProject().scenes;
    const seenSceneIds = new Set<string>();
    const cleanScenes: Array<Record<string, unknown>> = [];
    for (let si = 0; si < Math.min(rawScenes.length, 32); si += 1) {
      const sc = rawScenes[si];
      let scId = sanitizeSafeSlug(sc.scene_id, `scene_${si + 1}`);
      while (seenSceneIds.has(scId)) {
        scId = `scene_${si + 1}_${seenSceneIds.size + 1}`;
      }
      seenSceneIds.add(scId);
      const bgmMode =
        sc.bgm_mode === "custom_audio" || sc.bgm_mode === "none"
          ? sc.bgm_mode
          : "ace_step_1_5";
      const bpm = Math.max(40, Math.min(220, Math.round(Number(sc.bgm_bpm) || 96)));
      const bgmSeed = Math.max(0, Math.min(2147483647, Math.round(Number(sc.bgm_seed) || 1024)));
      cleanScenes.push({
        scene_id: scId,
        title: String(sc.title || `场景 ${si + 1}`).slice(0, 160),
        location_image: String(sc.location_image || ""),
        bgm_mode: bgmMode,
        bgm_prompt: String(sc.bgm_prompt || "").slice(0, 800),
        bgm_bpm: bpm,
        bgm_audio: String(sc.bgm_audio || ""),
        bgm_seed: bgmSeed,
      });
    }
    const defaultSceneId = String(cleanScenes[0]?.scene_id || "scene_1");

    const validShotTypes = new Set([
      "talking_single",
      "talking_dual",
      "action_i2v",
      "action_flf2v",
      "parallax_25d",
      "establishing",
    ]);
    const validOverrides = new Set([
      "",
      "auto",
      "anisora_v32",
      "wan22_i2v",
      "wan22_s2v",
      "infinitetalk",
      "ltx23",
      "parallax_25d",
    ]);

    const seenShotIds = new Set<string>();
    const hydratedShots: Array<Record<string, unknown>> = [];
    for (let idx = 0; idx < Math.min(baseProj.shots.length, 64); idx += 1) {
      const shot = baseProj.shots[idx];
      let shotId = sanitizeSafeSlug(shot.shot_id, `shot_${String(idx + 1).padStart(2, "0")}`);
      while (seenShotIds.has(shotId)) {
        shotId = `shot_${String(idx + 1).padStart(2, "0")}_${seenShotIds.size + 1}`;
      }
      seenShotIds.add(shotId);
      const scId = sanitizeSafeSlug(shot.scene_id, defaultSceneId);
      const castRefs = await collectShotCharacterRefDataUrls(shot);
      const sceneRef = await resolveShotSceneRefDataUrl(shot);
      const hydratedDialogues: Array<Record<string, unknown>> = [];
      for (const line of (shot.dialogues || []).slice(0, 4)) {
        if (!String(line.text_primary || "").trim()) continue;
        let voiceRefAudio = String(line.voice_ref_audio || "");
        const rec = castItems.value.find((c) => c.id === line.speaker_id);
        if (!voiceRefAudio && rec?.has_voice_ref && rec.voice_ref_filename) {
          try {
            const vres = await colabOneGetAnimeCastVoiceAudio(
              rec.id,
              rec.voice_ref_filename,
            );
            if (vres?.data_url) voiceRefAudio = vres.data_url;
          } catch {
            // fallback to preset
          }
        }
        const voiceRefText = String(
          line.voice_ref_text || (voiceRefAudio ? rec?.voice_ref_text || "" : ""),
        ).slice(0, 600);
        const lang =
          line.language === "ja" || line.language === "en" ? line.language : "zh";
        hydratedDialogues.push({
          speaker_id: String(line.speaker_id || "").slice(0, 80),
          speaker_name: String(line.speaker_name || "").slice(0, 120),
          text_primary: String(line.text_primary || "").slice(0, 1200),
          text_secondary: String(line.text_secondary || "").slice(0, 1200),
          language: lang,
          tts_engine: String(line.tts_engine || rec?.tts_engine || "indextts2").slice(0, 80),
          voice_preset: String(line.voice_preset || rec?.voice_preset || "anime_zh_shonen").slice(0, 64),
          voice_prompt: String(line.voice_prompt || rec?.voice_prompt || "").slice(0, 600),
          voice_ref_audio: voiceRefAudio,
          voice_ref_text: voiceRefText,
          emotion_prompt: String(line.emotion_prompt || "").slice(0, 240),
          emotion_ref_audio: String(line.emotion_ref_audio || ""),
        });
      }
      const rawOverride = String(shot.video_engine_override || "").trim().toLowerCase();
      const rawShotType = String(shot.shot_type || "action_i2v").trim().toLowerCase();
      const dur = Math.max(1.5, Math.min(20.0, Number(shot.duration_seconds) || 4.0));
      const seed = Math.max(0, Math.min(2147483647, Math.round(Number(shot.seed) || 202601 + idx * 37)));
      hydratedShots.push({
        shot_id: shotId,
        scene_id: seenSceneIds.has(scId) ? scId : defaultSceneId,
        title: String(shot.title || `镜头 ${idx + 1}`).slice(0, 160),
        shot_type: validShotTypes.has(rawShotType) ? rawShotType : "action_i2v",
        video_engine_override: validOverrides.has(rawOverride) ? rawOverride : "auto",
        cast_ids: Array.isArray(shot.cast_ids) ? shot.cast_ids.slice(0, 8).map(String) : [],
        cast_images: castRefs.slice(0, 12),
        scene_image: sceneRef,
        start_keyframe: String(shot.start_keyframe || ""),
        end_keyframe: String(shot.end_keyframe || ""),
        visual_prompt: String(shot.visual_prompt || "").slice(0, 4000),
        camera_motion: String(shot.camera_motion || "auto").slice(0, 120),
        duration_seconds: dur,
        dialogues: hydratedDialogues,
        sfx_prompt: String(shot.sfx_prompt || "").slice(0, 600),
        anime_sfx_tags: Array.isArray(shot.anime_sfx_tags)
          ? shot.anime_sfx_tags.slice(0, 8).map(String)
          : [],
        custom_sfx_audio: String(shot.custom_sfx_audio || ""),
        seed,
      });
    }

    const episodePayload: Record<string, unknown> = {
      project_id: sanitizeSafeSlug(baseProj.id, `ep_${Date.now()}`),
      title: String(baseProj.title || "2D 动漫剧集").slice(0, 160),
      anime_style: baseProj.anime_style === "cn_cinematic" ? "cn_cinematic" : "jp_cel",
      aspect_ratio: baseProj.aspect_ratio === "9:16" ? "9:16" : "16:9",
      target_fps: Math.max(12, Math.min(30, Math.round(Number(baseProj.target_fps) || 24))),
      keyframe_engine: baseProj.keyframe_engine === "minimax_h3" ? "minimax_h3" : "qwen21",
      video_engine: baseProj.video_engine || "wan_hybrid",
      precision_mode:
        baseProj.precision_mode === "bf16_hybrid" || baseProj.precision_mode === "fp8_fast"
          ? baseProj.precision_mode
          : "auto",
      sfx_engine:
        baseProj.sfx_engine === "hunyuan_foley" ||
        baseProj.sfx_engine === "mmaudio_v2" ||
        baseProj.sfx_engine === "off"
          ? baseProj.sfx_engine
          : "auto",
      upscale_mode:
        baseProj.upscale_mode === "flashvsr_plus" || baseProj.upscale_mode === "none"
          ? baseProj.upscale_mode
          : "anime_2x_sharp",
      deflicker_enabled: Boolean(baseProj.deflicker_enabled),
      subtitle_mode:
        baseProj.subtitle_mode === "zh" ||
        baseProj.subtitle_mode === "ja" ||
        baseProj.subtitle_mode === "none"
          ? baseProj.subtitle_mode
          : "bilingual_zh_ja",
      subtitle_burn_in: Boolean(baseProj.subtitle_burn_in),
      export_stems_pack: Boolean(baseProj.export_stems_pack),
      scenes: cleanScenes,
      shots: hydratedShots,
    };

    emit("submit-episode", episodePayload);
    emit("update:open", false);
  } catch (err) {
    emit("notify", err instanceof Error ? err.message : "同步剧集分镜失败", "error");
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <AModal
    :open="open"
    :title="t('anime.storyboardTitle')"
    :width="'min(97vw, 1380px)'"
    :centered="true"
    :footer="null"
    :z-index="1055"
    wrap-class-name="co-anime-sb-modal-wrap"
    @update:open="(val) => emit('update:open', val)"
  >
    <div class="co-anime-sb-shell">
      <!-- Top Episode & Action Bar -->
      <header class="co-anime-sb-topbar">
        <div class="co-anime-sb-proj-controls">
          <ASelect
            :value="selectedProjectId || undefined"
            size="small"
            class="co-anime-sb-project-select"
            placeholder="切换已保存剧集工程"
            :dropdown-match-select-width="false"
            :loading="loadingProjects"
            allow-clear
            @change="(v) => loadProjectById(String(v || ''))"
          >
            <ASelectOption
              v-for="p in projectList"
              :key="p.id"
              :value="p.id"
            >
              {{ p.title }}（{{ p.shot_count ?? p.shots?.length ?? 0 }} 镜）
            </ASelectOption>
          </ASelect>

          <AInput
            v-model:value="project.title"
            size="small"
            class="co-anime-sb-title-input"
            placeholder="剧集标题"
          />

          <AButton size="small" @click="handleNewProject">
            <template #icon><PhPlus :size="13" /></template>
            {{ t("anime.projectNewBtn") }}
          </AButton>
          <AButton
            size="small"
            :loading="savingProject"
            @click="handleSaveProject(false)"
          >
            <template #icon><PhFloppyDisk :size="13" /></template>
            {{ t("anime.projectSaveBtn") }}
          </AButton>
          <APopconfirm
            v-if="project.id"
            title="确定删除当前剧集工程？"
            ok-text="删除"
            cancel-text="取消"
            :ok-button-props="{ danger: true }"
            @confirm="handleDeleteCurrentProject"
          >
            <AButton size="small" danger type="text">
              <template #icon><PhTrash :size="13" /></template>
            </AButton>
          </APopconfirm>
        </div>

        <div class="co-anime-sb-top-actions">
          <AButton size="small" @click="emit('open-cast')">
            <template #icon><PhUserFocus :size="14" /></template>
            {{ t("anime.openCastStudioBtn") }}（{{ castItems.length }}）
          </AButton>
          <AButton v-if="!shareMode" size="small" @click="openCacheManager">
            <template #icon><PhHardDrives :size="14" /></template>
            {{ t("anime.cacheManageBtn") }}
          </AButton>
          <AButton
            size="small"
            type="primary"
            :loading="submitting"
            @click="handleSyncAndRenderEpisode"
          >
            <template #icon><PhPlay :size="14" weight="fill" /></template>
            {{ t("anime.submitEpisodeBtn") }}
          </AButton>
        </div>
      </header>

      <div class="co-anime-sb-scroll-body">
        <!-- Global Production Config Strip -->
        <section class="co-anime-sb-global-bar">
          <div class="co-anime-sb-mini-field">
            <span>2D 画风</span>
            <ASelect
              v-model:value="project.anime_style"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="jp_cel">日系赛璐璐</ASelectOption>
              <ASelectOption value="cn_cinematic">国漫厚涂光影</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>画幅</span>
            <ASelect
              v-model:value="project.aspect_ratio"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="16:9">16:9 横屏番剧</ASelectOption>
              <ASelectOption value="9:16">9:16 竖屏漫剧</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>关键帧引擎</span>
            <ASelect
              v-model:value="project.keyframe_engine"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="qwen21">Qwen-Image-2.1</ASelectOption>
              <ASelectOption value="minimax_h3">MiniMax-H3</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>视频路由</span>
            <ASelect
              v-model:value="project.video_engine"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="wan_hybrid">旗舰智能路由（推荐）</ASelectOption>
              <ASelectOption value="anisora_v32">Index-AniSora V3.2</ASelectOption>
              <ASelectOption value="wan22_s2v">Wan2.2-S2V 14B</ASelectOption>
              <ASelectOption value="infinitetalk">InfiniteTalk</ASelectOption>
              <ASelectOption value="ltx23">LTX-2.3 22B（懒加载）</ASelectOption>
              <ASelectOption value="parallax_25d">2.5D 轻动态视差</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>显存/内存协同</span>
            <ASelect
              v-model:value="project.precision_mode"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="auto">自动自适应</ASelectOption>
              <ASelectOption value="bf16_hybrid">强制 BF16 内存卸载</ASelectOption>
              <ASelectOption value="fp8_fast">FP8 极速省显存</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>拟音 SFX</span>
            <ASelect
              v-model:value="project.sfx_engine"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="auto">自动选择</ASelectOption>
              <ASelectOption value="hunyuan_foley">HunyuanVideo-Foley</ASelectOption>
              <ASelectOption value="mmaudio_v2">MMAudio V2</ASelectOption>
              <ASelectOption value="off">关闭 AI 拟音</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>2D 超分</span>
            <ASelect
              v-model:value="project.upscale_mode"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="anime_2x_sharp">2x-AnimeSharpV4（推荐）</ASelectOption>
              <ASelectOption value="flashvsr_plus">FlashVSR+（扩散超分）</ASelectOption>
              <ASelectOption value="none">关闭超分</ASelectOption>
            </ASelect>
          </div>
          <div class="co-anime-sb-mini-field">
            <span>字幕模式</span>
            <ASelect
              v-model:value="project.subtitle_mode"
              size="small"
              :dropdown-match-select-width="false"
            >
              <ASelectOption value="bilingual_zh_ja">中日双语</ASelectOption>
              <ASelectOption value="zh">仅中文</ASelectOption>
              <ASelectOption value="ja">仅日文</ASelectOption>
              <ASelectOption value="none">关闭字幕</ASelectOption>
            </ASelect>
          </div>
        <div class="co-anime-sb-toggles">
          <label>
            <ASwitch v-model:checked="project.deflicker_enabled" size="small" />
            <span>去闪烁</span>
          </label>
          <label>
            <ASwitch v-model:checked="project.subtitle_burn_in" size="small" />
            <span>烧录字幕</span>
          </label>
          <label>
            <ASwitch v-model:checked="project.export_stems_pack" size="small" />
            <span>导出分轨</span>
          </label>
        </div>
      </section>

      <!-- Collapsible AI Director Script Breakdown -->
      <section class="co-anime-sb-director-box">
        <div class="co-anime-sb-director-head">
          <div class="co-anime-sb-director-title">
            <PhSparkle :size="15" weight="duotone" />
            <strong>{{ t("anime.directorSectionTitle") }}</strong>
            <ATag :bordered="false" color="blue" class="co-anime-sb-director-tag">
              自动拆解画面、运镜、中日双语对白、情绪、SFX 与 BGM
            </ATag>
          </div>
          <AButton
            size="small"
            type="link"
            @click="directorCollapsed = !directorCollapsed"
          >
            {{ directorCollapsed ? "展开剧本区" : "收起" }}
          </AButton>
        </div>

        <div v-if="!directorCollapsed" class="co-anime-sb-director-body">
          <AInput.TextArea
            v-model:value="project.story_outline"
            :rows="3"
            placeholder="粘贴你的动漫大纲、漫剧剧本或小说片段。例如：雨夜霓虹天台上，银发少女林渊拔出太刀迎战宿敌，两人激烈对峙后少女纵身跃起一剑破风..."
          />
          <div class="co-anime-sb-director-bar">
            <label class="co-anime-sb-inline-ctrl">
              <span>分镜数</span>
              <AInputNumber
                v-model:value="directorShotCount"
                size="small"
                :min="2"
                :max="16"
                style="width: 68px"
              />
            </label>
            <div class="co-anime-sb-inline-ctrl">
              <span>台词语言</span>
              <ASelect
                v-model:value="directorLanguage"
                size="small"
                style="width: 120px"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="bilingual_zh_ja">中日双语</ASelectOption>
                <ASelectOption value="zh">中文国漫</ASelectOption>
                <ASelectOption value="ja">日语日番</ASelectOption>
              </ASelect>
            </div>
            <div class="co-anime-sb-inline-ctrl">
              <span>导演模型</span>
              <ASelect
                v-model:value="directorProvider"
                size="small"
                style="width: 204px"
                :dropdown-match-select-width="false"
              >
                <ASelectOption value="auto" :disabled="externalApiDisabled">
                  自动（优先已配 LLM）
                </ASelectOption>
                <ASelectOption value="openai" :disabled="externalApiDisabled">
                  OpenAI
                </ASelectOption>
                <ASelectOption value="volcengine" :disabled="externalApiDisabled">
                  火山引擎 Ark
                </ASelectOption>
                <ASelectOption value="offline">内置离线拆解</ASelectOption>
              </ASelect>
            </div>
            <AButton
              type="primary"
              size="small"
              :loading="directorLoading"
              @click="handleDirectorBreakdown"
            >
              <template #icon><PhMagicWand :size="14" /></template>
              {{ t("anime.directorRunBtn") }}
            </AButton>
          </div>
        </div>
      </section>

      <!-- Scene Continuous BGM Strip -->
      <section v-if="project.scenes[0]" class="co-anime-sb-bgm-strip">
        <div class="co-anime-sb-bgm-label">
          <PhMusicNotes :size="15" weight="duotone" />
          <strong>场景连续 BGM</strong>
        </div>
        <ASelect
          v-model:value="project.scenes[0].bgm_mode"
          size="small"
          style="width: 205px"
          :dropdown-match-select-width="false"
        >
          <ASelectOption value="ace_step_1_5">
            ACE-Step v1.5 原生作曲
          </ASelectOption>
          <ASelectOption value="custom_audio">上传自定义 BGM</ASelectOption>
          <ASelectOption value="none">无背景音乐</ASelectOption>
        </ASelect>
        <AInput
          v-if="project.scenes[0].bgm_mode === 'ace_step_1_5'"
          v-model:value="project.scenes[0].bgm_prompt"
          size="small"
          class="co-anime-sb-bgm-input"
          placeholder="配乐风格提示词，如：epic anime orchestral battle theme, strings and taiko, instrumental"
        />
        <label
          v-if="project.scenes[0].bgm_mode === 'ace_step_1_5'"
          class="co-anime-sb-inline-ctrl"
        >
          <span>BPM</span>
          <AInputNumber
            v-model:value="project.scenes[0].bgm_bpm"
            size="small"
            :min="50"
            :max="200"
            style="width: 68px"
          />
        </label>
        <div
          v-if="project.scenes[0].bgm_mode === 'custom_audio'"
          class="co-anime-sb-inline-ctrl"
          style="flex: 1"
        >
          <AButton size="small" @click="bgmUploadInputRef?.click()">
            <template #icon><PhUploadSimple :size="13" /></template>
            选择音频文件
          </AButton>
          <AButton
            size="small"
            type="primary"
            ghost
            @click="openAudioLibraryForBgm"
          >
            <template #icon><PhMusicNotes :size="13" /></template>
            {{ t("audioLib.pickFromLibraryBtn") }}
          </AButton>
          <span class="co-anime-sb-muted">
            {{ project.scenes[0].bgm_filename || "未选择" }}
          </span>
        </div>
        <input
          ref="bgmUploadInputRef"
          type="file"
          accept="audio/*"
          style="display: none"
          @change="onCustomBgmUploadChange"
        />
      </section>

      <!-- Storyboard Shot List Toolbar -->
      <div class="co-anime-sb-shots-head">
        <div class="co-anime-sb-shots-meta">
          <PhFilmSlate :size="16" weight="duotone" />
          <strong>分镜时间线（共 {{ project.shots.length }} 镜 · 预估约 {{ totalEstimatedSeconds.toFixed(1) }} 秒）</strong>
        </div>
        <div class="co-anime-sb-shots-actions">
          <AButton
            size="small"
            :loading="batchKfLoading"
            :disabled="!canUseGpu"
            @click="handleBatchGenerateMissingKeyframes"
          >
            <template #icon><PhImage :size="14" /></template>
            {{ t("anime.batchKeyframeBtn") }}
          </AButton>
          <AButton size="small" type="primary" ghost @click="addShot">
            <template #icon><PhPlus :size="14" /></template>
            {{ t("anime.addShotBtn") }}
          </AButton>
        </div>
      </div>

      <!-- Shot Cards List -->
      <div class="co-anime-sb-shots-scroll">
        <article
          v-for="(shot, sIdx) in project.shots"
          :key="shot.shot_id + '_' + sIdx"
          class="co-anime-shot-card"
        >
          <!-- Left Visual Keyframe Preview Column -->
          <div class="co-anime-shot-visual">
            <div class="co-anime-shot-badge-row">
              <ATag color="blue" :bordered="false">
                #{{ sIdx + 1 }} · {{ shot.shot_id }}
              </ATag>
              <div class="co-anime-shot-order-btns">
                <AButton
                  size="small"
                  type="text"
                  :disabled="sIdx === 0"
                  @click="moveShot(sIdx, -1)"
                >
                  <template #icon><PhArrowUp :size="12" /></template>
                </AButton>
                <AButton
                  size="small"
                  type="text"
                  :disabled="sIdx === project.shots.length - 1"
                  @click="moveShot(sIdx, 1)"
                >
                  <template #icon><PhArrowDown :size="12" /></template>
                </AButton>
                <AButton
                  size="small"
                  type="text"
                  @click="duplicateShot(sIdx)"
                >
                  <template #icon><PhCopy :size="12" /></template>
                </AButton>
                <AButton
                  size="small"
                  type="text"
                  danger
                  @click="removeShot(sIdx)"
                >
                  <template #icon><PhTrash :size="12" /></template>
                </AButton>
              </div>
            </div>

            <div class="co-anime-kf-frame">
              <img
                v-if="shot.start_keyframe"
                :src="shot.start_keyframe"
                :alt="shot.title"
                class="co-anime-kf-img"
                @click="previewImageUrl = shot.start_keyframe || ''"
              />
              <div v-else class="co-anime-kf-placeholder">
                <PhImage :size="24" />
                <span>待生成 2D 首帧关键帧</span>
              </div>
            </div>

            <div class="co-anime-kf-btn-row">
              <AButton
                size="small"
                type="primary"
                ghost
                :loading="Boolean(shotBusyMap[shot.shot_id])"
                :disabled="!canUseGpu"
                @click="handleGenerateShotKeyframe(sIdx, 'start')"
              >
                <template #icon><PhMagicWand :size="12" /></template>
                {{ t("anime.genKeyframeBtn") }}
              </AButton>
              <AButton
                size="small"
                :disabled="!canUseGpu || !shot.start_keyframe"
                @click="openSurgicalEditModal(sIdx, 'start')"
              >
                <template #icon><PhPencilSimple :size="12" /></template>
                {{ t("anime.editKeyframeBtn") }}
              </AButton>
              <AButton
                size="small"
                @click="triggerKeyframeUpload(sIdx, 'start')"
              >
                <template #icon><PhUploadSimple :size="12" /></template>
              </AButton>
            </div>

            <!-- Optional End Keyframe (for FLF2V Start+End interpolation) -->
            <div
              v-if="shot.shot_type === 'action_flf2v'"
              class="co-anime-end-kf-box"
            >
              <div class="co-anime-end-kf-head">
                <span>尾帧（FLF2V 首尾帧控制）</span>
                <div class="co-anime-end-kf-actions">
                  <AButton
                    size="small"
                    type="link"
                    :disabled="!canUseGpu"
                    @click="openSurgicalEditModal(sIdx, 'end')"
                  >
                    AI 生成尾帧
                  </AButton>
                  <AButton
                    size="small"
                    type="link"
                    @click="triggerKeyframeUpload(sIdx, 'end')"
                  >
                    上传
                  </AButton>
                </div>
              </div>
              <img
                v-if="shot.end_keyframe"
                :src="shot.end_keyframe"
                alt="尾帧"
                class="co-anime-kf-img is-small"
                @click="previewImageUrl = shot.end_keyframe || ''"
              />
            </div>
          </div>

          <!-- Right Shot Configuration Column -->
          <div class="co-anime-shot-config">
            <div class="co-anime-shot-row-4">
              <div class="co-anime-sb-mini-field">
                <span>镜头类型与路由</span>
                <ASelect
                  v-model:value="shot.shot_type"
                  size="small"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption
                    v-for="opt in shotTypeOptions"
                    :key="opt.value"
                    :value="opt.value"
                  >
                    {{ opt.label }}
                  </ASelectOption>
                </ASelect>
              </div>

              <div class="co-anime-sb-mini-field">
                <span>出场角色（绑定定妆照）</span>
                <ASelect
                  v-model:value="shot.cast_ids"
                  mode="multiple"
                  size="small"
                  placeholder="选择角色"
                  :max-tag-count="2"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption
                    v-for="c in characterCast"
                    :key="c.id"
                    :value="c.id"
                  >
                    {{ c.name }}
                  </ASelectOption>
                </ASelect>
              </div>

              <div class="co-anime-sb-mini-field">
                <span>背景场景（可选）</span>
                <ASelect
                  v-model:value="shot.scene_cast_id"
                  size="small"
                  allow-clear
                  placeholder="默认场景"
                  :dropdown-match-select-width="false"
                >
                  <ASelectOption
                    v-for="sc in sceneCast"
                    :key="sc.id"
                    :value="sc.id"
                  >
                    {{ sc.name }}
                  </ASelectOption>
                </ASelect>
              </div>

              <div class="co-anime-shot-mini-pair">
                <label class="co-anime-sb-mini-field">
                  <span>运镜</span>
                  <AInput
                    v-model:value="shot.camera_motion"
                    size="small"
                    placeholder="slow_push_in"
                  />
                </label>
                <label class="co-anime-sb-mini-field">
                  <span>时长(秒)</span>
                  <AInputNumber
                    v-model:value="shot.duration_seconds"
                    size="small"
                    :min="1.5"
                    :max="12"
                    :step="0.5"
                    style="width: 100%"
                  />
                </label>
              </div>
            </div>

            <label class="co-anime-sb-mini-field">
              <span>2D 分镜画面与动作提示词</span>
              <AInput.TextArea
                v-model:value="shot.visual_prompt"
                :rows="2"
                placeholder="描述人物表情、动作、构图和光影，例如：2D anime medium close-up, silver-haired heroine turns toward camera on neon rainy rooftop, dramatic lighting"
              />
            </label>

            <!-- Bilingual Dialogue Lines -->
            <div class="co-anime-shot-dialogue-box">
              <div class="co-anime-shot-subhead">
                <span>角色对白与双语字幕（音频优先驱动口型与节奏；添加 2 条即启用双人对手戏）</span>
                <AButton
                  size="small"
                  type="link"
                  @click="addDialogueLine(shot)"
                >
                  <template #icon><PhPlus :size="12" /></template>
                  添加对白
                </AButton>
              </div>

              <div
                v-for="(line, dIdx) in shot.dialogues"
                :key="dIdx"
                class="co-anime-dialogue-row"
              >
                <ASelect
                  :value="line.speaker_id"
                  size="small"
                  style="width: 120px"
                  placeholder="角色"
                  :dropdown-match-select-width="false"
                  @change="(val) => onDialogueSpeakerChange(line, String(val))"
                >
                  <ASelectOption
                    v-for="c in characterCast"
                    :key="c.id"
                    :value="c.id"
                  >
                    {{ c.name }}
                  </ASelectOption>
                </ASelect>
                <AInput
                  v-model:value="line.text_primary"
                  size="small"
                  placeholder="主配音台词（中文或日文）"
                  style="flex: 1.4 1 160px; min-width: 140px"
                />
                <AInput
                  v-model:value="line.text_secondary"
                  size="small"
                  placeholder="副双语字幕（可选）"
                  style="flex: 1.1 1 140px; min-width: 120px"
                />
                <AInput
                  v-model:value="line.emotion_prompt"
                  size="small"
                  placeholder="情绪（如：激动/低语）"
                  style="width: 130px"
                />
                <AButton
                  size="small"
                  type="text"
                  danger
                  @click="shot.dialogues.splice(dIdx, 1)"
                >
                  <template #icon><PhTrash :size="12" /></template>
                </AButton>
              </div>
            </div>

            <!-- SFX Foley & Procedural Anime Cue Chips -->
            <div class="co-anime-shot-sfx-row">
              <AInput
                v-model:value="shot.sfx_prompt"
                size="small"
                placeholder="AI 拟音提示词（如：rain on concrete, metallic sword draw）"
                style="flex: 1"
              />
              <div class="co-anime-sfx-chips">
                <button
                  v-for="tag in proceduralSfxOptions"
                  :key="tag.id"
                  type="button"
                  class="co-anime-sfx-chip"
                  :class="{
                    'is-active': (shot.anime_sfx_tags || []).includes(tag.id),
                  }"
                  @click="toggleSfxTag(shot, tag.id)"
                >
                  {{ tag.label }}
                </button>
              </div>
              <AButton size="small" @click="triggerSfxUpload(sIdx)">
                <template #icon><PhUploadSimple :size="12" /></template>
                {{ shot.custom_sfx_filename ? "已传音效" : "自定义音效" }}
              </AButton>
              <AButton
                size="small"
                type="link"
                @click="openAudioLibraryForShotSfx(sIdx)"
              >
                <template #icon><PhMusicNotes :size="12" /></template>
                {{ t("audioLib.pickFromLibraryShort") }}
              </AButton>
            </div>
          </div>
        </article>
      </div>

      <input
        ref="kfUploadInputRef"
        type="file"
        accept="image/png,image/jpeg,image/webp"
        style="display: none"
        @change="onKeyframeUploadChange"
      />
      <input
        ref="sfxUploadInputRef"
        type="file"
        accept="audio/*"
        style="display: none"
        @change="onCustomSfxUploadChange"
      />
      </div>
    </div>

    <ColabOneAudioLibraryModal
      v-model:open="audioLibPickerOpen"
      mode="picker"
      :initial-category="audioLibPickerCategory"
      :share-mode="shareMode"
      :z-index="1075"
      @select="handlePickedAudioLibraryAsset"
      @notify="(msg, kind) => emit('notify', msg, kind)"
    />

    <!-- Qwen-Image-Edit 2511 Surgical Keyframe Refinement Modal -->
    <AModal
      v-model:open="editModalOpen"
      :title="
        editModalTargetSlot === 'end'
          ? 'Qwen-Image-Edit 2511 · 基于首帧生成 FLF2V 尾帧'
          : 'Qwen-Image-Edit 2511 · 单镜局部精修'
      "
      :width="560"
      :centered="true"
      :z-index="1080"
      ok-text="开始远端精修"
      cancel-text="取消"
      :confirm-loading="editModalRunning"
      @ok="handleRunSurgicalEdit"
    >
      <div class="co-anime-edit-modal-body">
        <p class="co-anime-sb-muted">
          自动锁定当前分镜的原始画风、背景与人物身份，只按指令修改表情、手势、道具或动作收尾姿态。
        </p>
        <AInput.TextArea
          v-model:value="editModalInstruction"
          :rows="4"
          placeholder="请输入精修指令，例如：把人物改成惊喜微笑并举起发光法杖"
        />
      </div>
    </AModal>

    <!-- Remote Colab Model Cache Manager Modal -->
    <AModal
      v-model:open="cacheModalOpen"
      :title="t('anime.cacheModalTitle')"
      :width="640"
      :centered="true"
      :footer="null"
      :z-index="1080"
    >
      <div class="co-anime-cache-body">
        <AAlert
          v-if="!canUseGpu"
          type="info"
          show-icon
          :message="t('anime.gpuRequiredHint')"
        />
        <div v-else-if="cacheLoading" class="co-anime-sb-muted">
          正在扫描远端 Colab 模型权重缓存...
        </div>
        <div v-else class="co-anime-cache-list">
          <div
            v-for="g in cacheGroups"
            :key="g.group"
            class="co-anime-cache-row"
          >
            <ACheckbox
              :checked="selectedCacheGroups.includes(g.group)"
              :disabled="g.cached_bytes <= 0"
              @change="
                (e: { target: { checked: boolean } }) => {
                  if (e.target.checked) {
                    selectedCacheGroups = [...selectedCacheGroups, g.group];
                  } else {
                    selectedCacheGroups = selectedCacheGroups.filter(
                      (x) => x !== g.group,
                    );
                  }
                }
              "
            >
              <strong>{{ g.group }}</strong>
              <span class="co-anime-sb-muted">
                （已缓存 {{ g.cached_files }}/{{ g.files }} · 占用
                {{ formatBytesGB(g.cached_bytes) }} / 完整约
                {{ formatBytesGB(g.expected_bytes) }}）
              </span>
            </ACheckbox>
          </div>
        </div>

        <div class="co-anime-cache-footer">
          <AButton @click="cacheModalOpen = false">关闭</AButton>
          <AButton
            danger
            type="primary"
            :disabled="!canUseGpu || selectedCacheGroups.length === 0"
            :loading="cacheClearing"
            @click="handleClearSelectedCache"
          >
            <template #icon><PhTrash :size="14" /></template>
            {{ t("anime.cacheClearSelected") }}
          </AButton>
        </div>
      </div>
    </AModal>

    <!-- Fullscreen Keyframe Preview -->
    <AModal
      :open="Boolean(previewImageUrl)"
      title="预览分镜关键帧"
      :footer="null"
      :width="820"
      :centered="true"
      :z-index="1095"
      @cancel="previewImageUrl = ''"
    >
      <img
        v-if="previewImageUrl"
        :src="previewImageUrl"
        alt="预览分镜关键帧"
        style="width: 100%; max-height: 80vh; object-fit: contain; border-radius: 8px"
      />
    </AModal>
  </AModal>
</template>

<style scoped>
:global(.co-anime-sb-modal-wrap .ant-modal) {
  max-width: calc(100vw - 32px);
  padding-bottom: 0;
}

:global(.co-anime-sb-modal-wrap .ant-modal-content) {
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
}

:global(.co-anime-sb-modal-wrap .ant-modal-header) {
  flex-shrink: 0;
}

:global(.co-anime-sb-modal-wrap .ant-modal-body) {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.co-anime-sb-shell {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.co-anime-sb-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-anime-sb-scroll-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  padding-right: 4px;
}

.co-anime-sb-proj-controls,
.co-anime-sb-top-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.co-anime-sb-project-select,
.co-anime-sb-title-input {
  width: 185px;
  max-width: 100%;
}

.co-anime-sb-bgm-input {
  flex: 1 1 200px;
  min-width: 160px;
}

.co-anime-sb-global-bar {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px 10px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  flex-shrink: 0;
  min-width: 0;
}

.co-anime-sb-mini-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-sb-mini-field :deep(.ant-select),
.co-anime-sb-mini-field :deep(.ant-input),
.co-anime-sb-mini-field :deep(.ant-input-number) {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

.co-anime-sb-toggles {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--co-secondary-text);
  padding-top: 6px;
  border-top: 1px dashed var(--co-border-secondary);
}

.co-anime-sb-toggles label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
}

.co-anime-sb-director-box {
  border: 1px solid var(--co-border);
  border-radius: 10px;
  padding: 10px 12px;
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
  min-width: 0;
}

.co-anime-sb-director-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-anime-sb-director-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
  font-size: 13px;
  color: var(--co-text);
}

.co-anime-sb-director-tag {
  max-width: 100%;
  white-space: normal;
  height: auto;
  line-height: 1.45;
  padding-block: 2px;
  margin-inline-end: 0;
}

.co-anime-sb-director-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-anime-sb-director-bar {
  display: flex;
  align-items: center;
  gap: 10px 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
  min-width: 0;
}

.co-anime-sb-inline-ctrl {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  max-width: 100%;
  min-width: 0;
  font-size: 12px;
  color: var(--co-secondary-text);
}

.co-anime-sb-inline-ctrl :deep(.ant-select),
.co-anime-sb-bgm-strip :deep(.ant-select) {
  max-width: 100%;
}

.co-anime-sb-bgm-strip {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  flex-shrink: 0;
  min-width: 0;
}

.co-anime-sb-bgm-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--co-text);
}

.co-anime-sb-shots-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.co-anime-sb-shots-meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--co-text);
}

.co-anime-sb-shots-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.co-anime-sb-shots-scroll {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.co-anime-shot-card {
  display: grid;
  grid-template-columns: 270px minmax(0, 1fr);
  gap: 14px;
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  min-width: 0;
}

.co-anime-shot-visual {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-anime-shot-badge-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.co-anime-shot-order-btns {
  display: flex;
  align-items: center;
  gap: 2px;
}

.co-anime-kf-frame {
  width: 100%;
  aspect-ratio: 16 / 9;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  display: flex;
  align-items: center;
  justify-content: center;
}

.co-anime-kf-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  cursor: zoom-in;
}

.co-anime-kf-img.is-small {
  height: 92px;
  border-radius: 6px;
}

.co-anime-kf-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--co-muted);
}

.co-anime-kf-btn-row {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.co-anime-end-kf-box {
  border-top: 1px dashed var(--co-border);
  padding-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-anime-end-kf-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-shot-config {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.co-anime-shot-row-4 {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1.2fr) minmax(0, 0.9fr) minmax(0, 1fr);
  gap: 8px;
  min-width: 0;
}

.co-anime-shot-mini-pair {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 0.8fr);
  gap: 6px;
  min-width: 0;
}

.co-anime-shot-dialogue-box {
  border: 1px solid var(--co-border);
  border-radius: 8px;
  padding: 8px 10px;
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.co-anime-shot-subhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: var(--co-secondary-text);
}

.co-anime-dialogue-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-anime-shot-sfx-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}

.co-anime-sfx-chips {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}

.co-anime-sfx-chip {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-secondary-text);
  font-size: 11.5px;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.co-anime-sfx-chip.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
}

.co-anime-sb-muted {
  font-size: 12px;
  color: var(--co-muted);
}

.co-anime-edit-modal-body,
.co-anime-cache-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-anime-cache-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 50vh;
  overflow-y: auto;
}

.co-anime-cache-row {
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
}

.co-anime-cache-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--co-border);
}

@media (max-width: 980px) {
  .co-anime-sb-global-bar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .co-anime-shot-card,
  .co-anime-shot-row-4 {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 560px) {
  .co-anime-sb-global-bar {
    grid-template-columns: minmax(0, 1fr);
  }

  .co-anime-sb-proj-controls,
  .co-anime-sb-top-actions {
    width: 100%;
  }

  .co-anime-sb-project-select,
  .co-anime-sb-title-input {
    flex: 1 1 100%;
    width: 100%;
  }
}
</style>
