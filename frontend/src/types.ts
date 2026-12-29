import { t } from "./i18n";

export type ColabOneEngineChoice = "auto" | "seppia" | "strata" | "sglang" | "llama_cpp";
export type ColabOneConcreteEngine = "seppia" | "strata" | "sglang" | "llama_cpp";
export type ColabOneSpeculativeChoice = "auto" | "dflash2" | "mtp" | "off";
export type ColabOneKvCacheChoice = "auto" | "bf16" | "q8_0" | "seal4" | "seal3" | "seal2" | "q4_0";
export type ColabOneModelFormat = "gguf" | "safetensors";

export interface ColabOneLlmEngineStatus {
  id?: ColabOneConcreteEngine;
  label?: string;
  version?: string;
  plan_label?: string;
  speculative_mode?: "dflash2" | "hybrid" | "mtp" | "off";
  drafter_id?: string;
  kv_cache_mode?: string;
  moe_cache_mib?: number;
  parallel_slots?: number;
  recommended_parallel_slots?: number;
  kv_pool_tokens?: number;
  kv_per_slot_dedicated?: boolean;
  ubatch_size?: number;
  attention_backend?: string;
  recommended_engine?: ColabOneConcreteEngine;
  fallback_reason?: string;
  estimated_tps?: string;
  speed_tier?: "ultra" | "fast" | "balanced" | "hybrid" | string;
  precision_note?: string;
  reason?: string;
  full_vram?: boolean;
}

export interface ColabOneModelDeployOptions {
  context_length: number;
  temperature: number;
  engine: ColabOneEngineChoice;
  speculative_mode: ColabOneSpeculativeChoice;
  kv_cache_mode: ColabOneKvCacheChoice;
  parallel_slots: number;
}

export interface ColabOneLastModelDeploy extends ColabOneModelDeployOptions {
  model_id: string;
  model_name?: string;
  repo?: string;
  filename?: string;
  gpu?: string;
  gpu_name?: string;
  gpu_vram_mib?: number;
  deployed_at?: number;
}

export interface ModelSpec {
  id: string;
  api_id?: string;
  pending_api_id?: string;
  kind?: "chat";
  format?: ColabOneModelFormat;
  engine?: ColabOneEngineChoice;
  speculative_mode?: ColabOneSpeculativeChoice;
  kv_cache_mode?: ColabOneKvCacheChoice;
  parallel_slots?: number;
  saved_options?: ColabOneModelDeployOptions;
  drafter_id?: string;
  context_length?: number;
  temperature?: number;
  cpu_moe_layers?: number;
  name: string;
  description: string;
  repo?: string;
  common?: boolean;
  custom?: boolean;
  downloaded: boolean;
  loaded: boolean;
  size: number;
  cached_bytes?: number;
  min_vram_mib: number;
  files: { repo: string; path: string; size?: number; role?: string }[];
}
export interface CommonRepo {
  repo: string;
  name: string;
  note?: string;
  filename?: string;
  downloads?: number;
  likes?: number;
  added_at?: number;
}

export interface ColabOneHubRepoMeta {
  repo: string;
  downloads: number;
  likes: number;
  updated?: string;
  gated?: boolean;
  params?: string;
  family?: string;
  license?: string;
  fetched_at?: number;
}
export const COLABONE_WORKFLOW_QUEUE_DEFAULT_LIMIT = 10 as const;

export interface TaskStatus {
  id: string;
  kind: string;
  model_id: string;
  state: string;
  progress: number;
  message: string;
  error: string;
  workflow_name?: string;
  summary?: string;
  queue_position?: number;
  queue_ahead?: number;
  created_at?: number;
  started_at?: number | null;
  finished_at?: number | null;
  elapsed_seconds?: number | null;
  guest_share?: boolean;
  local_api?: boolean;
  drive_sync_warning?: string;
  logs?: {
    seq: number;
    time: number;
    message: string;
    level: string;
  }[];
  download?: {
    downloaded_bytes: number;
    total_bytes: number;
    speed_bps: number;
    eta_seconds: number | null;
    elapsed_seconds: number;
    resumed_bytes: number;
    threads: number;
    connections: number;
    phase: string;
    filename: string;
    file_index: number;
    file_count: number;
    active_files?: number;
    active_filenames?: string[];
    completed_files?: number;
    verifying_files?: number;
    backend?: string;
  };
}
export interface ColabOneComfyNodePatch {
  node_name: string;
  kind: "wav2vec2_hidden_states_hook";
}
export type ComfyNodePatch = ColabOneComfyNodePatch;
export interface ColabOneComfyTtsVoicePreset {
  id: string;
  name: string;
  gender: "female" | "male" | "neutral";
  style?: string;
  description?: string;
  prompt?: string;
  preview_text?: string;
  speaker_id?: string;
  seed?: number;
}
export type ComfyTtsVoicePreset = ColabOneComfyTtsVoicePreset;
export interface ColabOneComfyTtsEngineSpec {
  id: string;
  name: string;
  description: string;
  repo: string;
  revision: string;
  aux_repo?: string;
  aux_revision?: string;
  custom_voice_repo?: string;
  custom_voice_revision?: string;
  license: string;
  commercial_ok: boolean;
  license_notice: string;
  min_vram_mib: number;
  min_disk_mib?: number;
  sample_rate: number;
  max_segment_chars?: number;
  supports_voice_clone: boolean;
  supports_voice_design: boolean;
  supports_emotion_ref: boolean;
  supports_inline_tags: boolean;
  supports_custom_speakers?: boolean;
  pip_packages?: string[];
  source_repo?: string;
  source_commit?: string;
  voice_presets?: ColabOneComfyTtsVoicePreset[];
}
export type ComfyTtsEngineSpec = ColabOneComfyTtsEngineSpec;
export interface ColabOneComfyTtsPreviewRequest {
  engine_id: string;
  voice_preset?: string;
  preview_text?: string;
  voice_prompt?: string;
  emotion_prompt?: string;
  ref_audio_input_id?: string;
  ref_text?: string;
  emotion_ref_input_id?: string;
  hf_token?: string;
}
export interface ColabOneTtsPreviewResult {
  cached: boolean;
  local_cached?: boolean;
  preview_id: string;
  engine_id: string;
  voice_preset: string;
  text: string;
  sample_rate?: number;
  duration_seconds?: number;
  mime?: string;
  size?: number;
  sha256?: string;
  data?: string;
  task?: TaskStatus;
}
export interface ColabOneTtsPreviewPrefetchReadyItem {
  voice_preset: string;
  preview_id: string;
  local_cached?: boolean;
}
export interface ColabOneTtsPreviewPrefetchStatus {
  active: boolean;
  job_id?: string;
  engine_id: string;
  state: string;
  total: number;
  completed: number;
  failed: number;
  ready_items: ColabOneTtsPreviewPrefetchReadyItem[];
}
export interface ColabOneVoicePreviewMeta {
  sampleRate?: number;
  durationSeconds?: number;
  cached?: boolean;
  localCached?: boolean;
  engineName?: string;
  voiceLabel?: string;
}
export interface ColabOneComfyPipelineSpec {
  kind:
    | "comfy_standard"
    | "digital_human"
    | "fashion_tryon"
    | "anime_drama"
    | "short_drama"
    | "audio_extract";
  video_backend?:
    | "infinitetalk"
    | "longcat_avatar"
    | "longcat_avatar_native"
    | "anime_wan_hybrid"
    | "anime_ltx23"
    | "minimax_h3_ref2va"
    | "custom";
  default_tts_engine?: string;
  supported_tts_engines?: string[];
  max_segment_seconds?: number;
  tail_frame_offset_seconds?: number;
  output_fps?: number;
  target_width?: number;
  target_height?: number;
  upscale_mode?:
    | "none"
    | "ai_2x"
    | "lanczos"
    | "auto"
    | "seedvr2_7b"
    | "seedvr2_7b_sharp"
    | "flashvsr_plus"
    | "anime_2x_sharp";
  audio_node_key?: string;
  image_node_key?: string;
  prompt_node_key?: string;
  frames_node_key?: string;
  width_node_key?: string;
  height_node_key?: string;
  fps_node_key?: string;
  steps_node_key?: string;
  seed_node_key?: string;
}
export type ComfyPipelineSpec = ColabOneComfyPipelineSpec;
export interface WorkflowField {
  key: string;
  label: string;
  node_id: string;
  input_name: string;
  field_type:
    | "text"
    | "textarea"
    | "number"
    | "integer"
    | "boolean"
    | "select"
    | "image"
    | "audio";
  default?: string | number | boolean | null;
  options?: string[];
  min_value?: number | null;
  max_value?: number | null;
  step?: number | null;
  description?: string;
  group?: string;
  required?: boolean;
  visible_when?: Record<string, string | boolean> | null;
  option_labels?: Record<string, string>;
}
export interface WorkflowTemplate {
  id: string;
  name: string;
  description: string;
  source: "builtin" | "custom";
  min_vram_mib: number;
  min_disk_mib?: number;
  recommended_gpu?: string;
  license?: string;
  commercial_ok?: boolean;
  license_notice?: string;
  created_at?: number;
  updated_at?: number;
  node_count: number;
  fields: WorkflowField[];
  custom_nodes?: {
    name: string;
    repo: string;
    commit: string;
    install_requirements?: boolean;
  }[];
  node_patches?: ComfyNodePatch[];
  pip_packages?: string[];
  models?: {
    repo: string;
    revision: string;
    path: string;
    target_dir: string;
    size: number;
    sha256: string;
  }[];
  pipeline?: ComfyPipelineSpec | null;
  workflow?: Record<string, unknown>;
}
export type ColabOneWorkflowOutputExtension =
  | "png"
  | "jpg"
  | "jpeg"
  | "webp"
  | "gif"
  | "mp4"
  | "webm"
  | "wav"
  | "mp3"
  | "flac"
  | "srt"
  | "ass";
export interface ColabOneOutputRunConfig {
  score_mode?: "off" | "auto";
  reuse_draft_audio?: boolean;
  artifact_role?: string;
  subtitle_mode?: "auto" | "off";
  subtitle_preset?: string;
  subtitle_burned_in?: boolean;
  schema_version: number;
  workflow_id: string;
  workflow_name?: string;
  engine?: string;
  engine_label?: string;
  model_name?: string;
  fashion_model_id?: string;
  fashion_model_name?: string;
  hand_refiner?: string;
  hand_refiner_label?: string;
  hand_guard?: string;
  gpu_name?: string;
  provider_name?: string;
  quality_tier?: string;
  scene_preset?: string;
  aspect_preset?: string;
  steps?: number;
  seed?: number;
  tts_engine?: string;
  voice_preset?: string;
  vsr_engine?: string;
  params?: Record<string, unknown>;
}

export interface ColabOneWorkflowPreset {
  id: string;
  name: string;
  note?: string;
  workflow_id: string;
  workflow_name?: string;
  config: ColabOneOutputRunConfig;
  created_at: number;
  updated_at: number;
}

export type ColabOneAnimeCastCategory = "character" | "scene" | "prop";

export interface ColabOneAnimeCastImageItem {
  id: string;
  role: string;
  filename: string;
  mime: string;
  size?: number;
  sha256?: string;
  data_url?: string;
}

export interface ColabOneAnimeCastRecord {
  id: string;
  name: string;
  category: ColabOneAnimeCastCategory;
  style?: string;
  appearance_prompt_zh?: string;
  appearance_prompt_en?: string;
  tts_engine?: string;
  voice_preset?: string;
  voice_language?: "zh" | "ja" | string;
  voice_prompt?: string;
  voice_ref_text?: string;
  voice_ref_filename?: string;
  voice_ref_mime?: string;
  has_voice_ref?: boolean;
  images: ColabOneAnimeCastImageItem[];
  thumbnail_data_url?: string;
  created_at?: number;
  updated_at?: number;
}

export interface ColabOneAnimeDialogueLine {
  speaker_id: string;
  speaker_name: string;
  text_primary: string;
  text_secondary: string;
  language: "zh" | "ja" | string;
  tts_engine: string;
  voice_preset: string;
  voice_prompt: string;
  emotion_prompt: string;
  voice_ref_audio?: string;
  voice_ref_text?: string;
  emotion_ref_audio?: string;
}

export type ColabOneAnimeShotType =
  | "talking_single"
  | "talking_dual"
  | "action_i2v"
  | "action_flf2v"
  | "establishing"
  | "parallax_25d";

export interface ColabOneAnimeShotSpec {
  shot_id: string;
  scene_id: string;
  title: string;
  shot_type: ColabOneAnimeShotType;
  video_engine_override: string;
  cast_ids: string[];
  cast_images?: string[];
  scene_cast_id?: string;
  scene_image?: string;
  start_keyframe?: string;
  end_keyframe?: string;
  visual_prompt: string;
  camera_motion: string;
  duration_seconds: number;
  dialogues: ColabOneAnimeDialogueLine[];
  sfx_prompt: string;
  anime_sfx_tags: string[];
  custom_sfx_audio?: string;
  custom_sfx_filename?: string;
  seed: number;
}

export interface ColabOneAnimeSceneSpec {
  scene_id: string;
  title: string;
  location_cast_id?: string;
  location_image?: string;
  bgm_mode: "ace_step_1_5" | "custom_audio" | "none" | string;
  bgm_prompt: string;
  bgm_bpm: number;
  bgm_audio?: string;
  bgm_filename?: string;
  bgm_seed: number;
}

export interface ColabOneAnimeProjectRecord {
  id: string;
  title: string;
  story_outline?: string;
  anime_style: "jp_cel" | "cn_cinematic" | string;
  aspect_ratio: "16:9" | "9:16" | string;
  target_fps: number;
  keyframe_engine: "qwen21" | "minimax_h3" | string;
  video_engine: string;
  precision_mode: "auto" | "bf16_hybrid" | "fp8_fast" | string;
  sfx_engine: "auto" | "hunyuan_foley" | "mmaudio_v2" | "off" | string;
  upscale_mode: "anime_2x_sharp" | "flashvsr_plus" | "none" | string;
  deflicker_enabled: boolean;
  subtitle_mode: "bilingual_zh_ja" | "zh" | "ja" | "none" | string;
  subtitle_burn_in: boolean;
  export_stems_pack: boolean;
  scenes: ColabOneAnimeSceneSpec[];
  shots: ColabOneAnimeShotSpec[];
  shot_count?: number;
  created_at?: number;
  updated_at?: number;
}

export interface ColabOneAnimeCacheGroup {
  group: string;
  files: number;
  cached_files: number;
  cached_bytes: number;
  expected_bytes: number;
}

export interface WorkflowOutput {
  id: string;
  workflow_id: string;
  workflow_name: string;
  kind: "image" | "video" | "audio" | "subtitle";
  filename: string;
  extension: ColabOneWorkflowOutputExtension;
  mime: string;
  size: number;
  sha256?: string;
  created_at: number;
  elapsed: number;
  cu_consumed?: number;
  cu_rate?: number;
  gpu_name?: string;
  provider_name?: string;
  cu_estimated?: boolean;
  prompt_id?: string;
  storage?: "runtime" | "drive" | "local_api";
  drive_synced?: boolean;
  drive_exported?: boolean;
  drive_path?: string;
  drive_folder?: string;
  drive_file_id?: string;
  drive_web_view_link?: string;
  drive_previewable?: boolean;
  drive_mode?: string;
  share_id?: string;
  share_label?: string;
  task_id?: string;
  hand_audit?: Record<string, unknown> | null;
  is_inspect?: boolean;
  output_seq?: number;
  engine?: string;
  engine_label?: string;
  model_name?: string;
  fashion_model_id?: string;
  fashion_model_name?: string;
  hand_refiner?: string;
  hand_refiner_label?: string;
  hand_guard?: string;
  run_config?: ColabOneOutputRunConfig | null;
  protected_by_admin_share?: boolean;
  drama_series?: string;
  drama_episode?: number;
  drama_episode_title?: string;
  drama_artifact_role?: "episode" | "compilation" | "intermediate";
  drama_cut_label?: string;
  drama_stage_label?: string;
}
export interface ColabOneDriveOutputsStatus {
  syncing: boolean;
  last_synced_at?: number;
  can_direct_read: boolean;
  count: number;
  error?: string;
}
export interface ColabOneWorkflowAutoReleaseExported {
  id: string;
  filename: string;
  remote_folder?: string;
  drive_path?: string;
  drive_file_id?: string;
  drive_web_view_link?: string;
  already_exists?: boolean;
  size?: number;
}
export interface ColabOneWorkflowAutoReleaseStatus {
  enabled: boolean;
  state:
    | "idle"
    | "armed"
    | "syncing"
    | "releasing"
    | "released"
    | "failed"
    | "skipped"
    | string;
  task_id?: string;
  error?: string;
  message?: string;
  exported?: ColabOneWorkflowAutoReleaseExported[];
  updated_at?: number;
}
export interface ComfyCanvasStatus {
  state: string;
  enabled: boolean;
  mode: "named";
  url: string;
  error: string;
  checked_at: number;
  active_connections?: number;
}
export interface ComfyStatus {
  installed: boolean;
  running: boolean;
  state: string;
  port?: number;
  tag?: string;
  active_pack?: string;
  cached_tts_engines?: string[];
  tts_preview_prefetch?: ColabOneTtsPreviewPrefetchStatus | null;
  reclaimable_disk_bytes?: number;
  auto_release?: ColabOneWorkflowAutoReleaseStatus | null;
  queue_running: number;
  queue_pending: number;
  workflow_queue_limit?: number;
  workflow_queue_pending?: number;
  error: string;
  canvas?: ComfyCanvasStatus;
}
export type ColabOneCompactionMode = "auto" | "prune_only" | "off";
export type ColabOneCompactionStage =
  | "cache_hold"
  | "prune"
  | "summary"
  | "truncate"
  | "inline"
  | "explicit"
  | "";
export type ColabOneCompactionTrigger =
  | "proactive"
  | "reactive_overflow"
  | "reactive_kv_exhausted"
  | "inline"
  | "explicit_compact"
  | "";

export interface ColabOneCompactionPolicy {
  mode: ColabOneCompactionMode;
  trigger_pct: number;
}

export type ColabOneReasoningEffortPreset =
  | "auto"
  | "none"
  | "minimal"
  | "low"
  | "medium"
  | "high"
  | "xhigh"
  | "max";
export type ColabOneReasoningEffortMode = ColabOneReasoningEffortPreset | (string & {});

export type ColabOneReasoningProfileMode =
  | "numeric"
  | "multi_tier"
  | "binary"
  | "fixed_on"
  | "none_native"
  | "generic";

export interface ColabOneReasoningProfilePreset {
  value: string;
  numeric?: number;
  label_kind?: "on" | string;
}

export interface ColabOneReasoningLevelDescriptor {
  effort: string;
  description: string;
}

export interface ColabOneReasoningProfile {
  model_id?: string;
  family: string;
  mode: ColabOneReasoningProfileMode;
  source: "chat_template" | "model_family" | "generic" | string;
  supports_disable: boolean;
  supports_numeric: boolean;
  numeric_min: number;
  numeric_max: number;
  numeric_default: number;
  default_effort: string;
  presets: ColabOneReasoningProfilePreset[];
  supported_efforts: string[];
  supported_reasoning_levels?: ColabOneReasoningLevelDescriptor[];
  template_effort_key: string;
  template_toggle_key: string;
  rejects_medium: boolean;
  model_label?: string;
  llm_engine?: string | null;
}

export interface ColabOneReasoningPolicy {
  default_effort: ColabOneReasoningEffortMode;
  override_client: boolean;
}

export interface ColabOneCompactionStats {
  total: number;
  cache_hits: number;
  saved_tokens_total: number;
}

export interface ColabOneCompactionPrunedTool {
  name: string;
  orig_tokens: number;
  pruned_tokens: number;
  preview?: string;
}

export interface ColabOneCompactionOutlineSegment {
  index: number;
  role: string;
  tokens: number;
  disposition: "system" | "summarized" | "pruned" | "truncated" | "kept" | string;
  preview: string;
}

export interface ColabOneCompactionBeforeOutline {
  total_messages: number;
  total_groups: number;
  roles_count: Record<string, number>;
  tool_calls_count: number;
  summarized_groups: number;
  retained_recent_groups: number;
  pruned_tools?: ColabOneCompactionPrunedTool[];
  segments?: ColabOneCompactionOutlineSegment[];
}

export interface ColabOneCompactionDetail {
  request_id: string;
  seq: number;
  kind: "chat" | "responses" | "messages" | "compact" | string;
  endpoint: string;
  model: string;
  created_at: number;
  trigger: ColabOneCompactionTrigger;
  policy_mode: ColabOneCompactionMode | "inline" | "explicit" | string;
  header_override: boolean;
  stage: ColabOneCompactionStage;
  original_tokens: number;
  compacted_tokens: number;
  saved_tokens: number;
  saved_pct: number;
  context_length: number;
  trigger_budget_tokens?: number | null;
  duration_ms?: number | null;
  cache_hit: boolean;
  pruned_tool_outputs_count: number;
  summarized_groups_count: number;
  retained_groups_count: number;
  chunks_count: number;
  summary_text: string;
  before_outline?: ColabOneCompactionBeforeOutline | null;
}

export interface PublicAPIRequestMetric {
  seq: number;
  id: string;
  kind: "chat" | "responses" | "messages" | "compact";
  endpoint: string;
  model: string;
  stream: boolean;
  state: "queued" | "running" | "completed" | "failed" | "cancelled";
  queue_position?: number;
  queue_wait_ms?: number;
  started_at: number;
  finished_at?: number | null;
  duration_ms: number;
  ttft_ms?: number | null;
  prompt_tokens?: number | null;
  original_prompt_tokens?: number | null;
  compacted_prompt_tokens?: number | null;
  compacted?: boolean;
  compaction_stage?: ColabOneCompactionStage;
  compaction_trigger?: ColabOneCompactionTrigger;
  compaction_cache_hit?: boolean;
  compaction_duration_ms?: number | null;
  has_compaction_detail?: boolean;
  completion_tokens?: number | null;
  tokens_per_second?: number | null;
  prompt_tokens_per_second?: number | null;
  estimated?: boolean;
  error?: string;
}
export interface PublicAPIStatus {
  state: string;
  enabled: boolean;
  mode: "named";
  url: string;
  error: string;
  streaming: boolean;
  checked_at: number;
  requests: number;
  active: number;
  queued?: number;
  max_parallel?: number;
  max_queue?: number;
  kv_pool_tokens?: number;
  active_kv_tokens_est?: number;
  completed: number;
  failed: number;
  last_request: number;
  last_tokens_per_second?: number | null;
  avg_tokens_per_second?: number | null;
  aggregate_tokens_per_second?: number | null;
  compaction_policy?: ColabOneCompactionPolicy;
  reasoning_policy?: ColabOneReasoningPolicy;
  reasoning_profile?: ColabOneReasoningProfile;
  compaction_stats?: ColabOneCompactionStats;
  recent_requests?: PublicAPIRequestMetric[];
}
export interface DriveStatus {
  connected: boolean;
  configured?: boolean;
  mode?: string;
  mount_path?: string;
  remote_folder?: string;
  pending?: number;
  error?: string;
  total_bytes?: number | null;
  free_bytes?: number | null;
}
export interface InstanceLocation {
  country: string;
  country_name?: string;
  region?: string;
  zone?: string;
}
export interface ResourceHistoryPoint {
  t: number;
  vram_pct: number;
  gpu_util?: number;
  ram_pct: number;
  cpu_pct?: number;
  disk_pct: number;
  disk_read_bps?: number;
  disk_write_bps?: number;
}
export interface SystemResources {
  cpu?: { cores: number; percent: number };
  memory?: {
    total_bytes: number;
    used_bytes: number;
    available_bytes: number;
    percent: number;
  };
  disk?: {
    total_bytes: number;
    used_bytes: number;
    free_bytes: number;
    percent: number;
    read_bps?: number;
    write_bps?: number;
  };
  gpu?: {
    name: string;
    total_mib: number;
    used_mib: number;
    util_percent?: number | null;
    temp_c?: number | null;
    power_w?: number | null;
    power_limit_w?: number | null;
  };
  history?: ResourceHistoryPoint[];
}
export type ColabOneLiveVisualEngine = "flashhead_lite" | "musetalk_bank" | "avatar_mini";
export type ColabOneLiveTtsEngine = "qwen3_tts" | "voxcpm2";
export type ColabOneLiveLlmMode = "local_gguf" | "external_api";
export type ColabOneLiveDirectorMode = "dialogue" | "director";
export type ColabOneLiveMicMode = "vad" | "ptt";
export type ColabOneLiveDirectorState =
  "IDLE" | "LISTENING" | "THINKING" | "SPEAKING" | "PERFORMING";

export interface ColabOneLiveVramBudget {
  asr_vad_mib?: number;
  tts_mib?: number;
  visual_mib?: number;
  personalive_mib?: number;
  nvenc_buffer_mib?: number;
  local_llm_mib?: number;
  safety_margin_mib?: number;
  total_required_mib?: number;
  co_located_required_mib?: number;
  hot_swap_peak_mib?: number;
  available_mib?: number;
  ok?: boolean;
  can_co_locate_llm?: boolean;
  can_co_locate_personalive?: boolean;
  personalive_mode?: "disabled" | "co_located" | "hot_swap" | "unsupported" | string;
  warnings?: string[];
  recommendations?: string[];
  // Compatibility aliases
  total_mib?: number;
  used_mib?: number;
  estimated_mib?: number;
  fits?: boolean;
}

export interface ColabOneLiveActionSpec {
  id: string;
  label: string;
  name?: string;
  kind: "loop" | "oneshot" | "dance" | "personalive_drive" | string;
  clip_path?: string;
  bgm_path?: string;
  duration_seconds?: number;
  trigger_keywords?: string[];
  ready?: boolean;
  description?: string;
}

export interface ColabOneLiveDrivingMotionSpec {
  id: string;
  label: string;
  clip_path?: string;
  sha256?: string;
  size?: number;
  bgm_path?: string;
  bgm_sha256?: string;
  duration_seconds?: number;
  trigger_keywords?: string[];
  created_at?: number;
  updated_at?: number;
}

export interface ColabOneLiveProductItem {
  id: string;
  name: string;
  price: string;
  highlights: string | string[];
  script_hint?: string;
  image_input_id?: string;
  tag?: string;
  updated_at?: number;
}

export interface ColabOneLiveAvatarManifest {
  id: string;
  name: string;
  persona_prompt?: string;
  portrait_path?: string;
  portrait_preview_data?: string;
  default_tts_engine?: ColabOneLiveTtsEngine;
  default_voice_preset?: string;
  actions: ColabOneLiveActionSpec[];
  products: ColabOneLiveProductItem[];
  created_at?: number;
  updated_at?: number;
}

export interface ColabOneLiveExternalLLMState {
  configured?: boolean;
  mode?: ColabOneLiveLlmMode;
  base_url: string;
  model: string;
  has_api_key: boolean;
  masked_api_key?: string;
  last_tested_at?: number;
  last_test_ok?: boolean;
  last_test_error?: string;
}

export interface ColabOneLiveTelemetry {
  fps: number;
  ttft_ms: number | null;
  ttfa_ms: number | null;
  e2e_ms: number | null;
  rtt_ms?: number | null;
  vram_used_mib?: number | null;
  vram_total_mib?: number | null;
  video_codec?: "h264" | "jpeg" | "fmp4" | string;
  audio_sample_rate?: number;
  epoch?: number;
  dropped_frames?: number;
  uptime_seconds?: number;
  updated_at?: number;
}

export interface ColabOneLiveStudioStatus {
  running: boolean;
  state: "stopped" | "starting" | "ready" | "error" | "stopping" | string;
  port?: number;
  ws_path?: string;
  ws_url?: string;
  director_state?: ColabOneLiveDirectorState;
  turn_epoch?: number;
  active_config?: {
    visual_engine?: ColabOneLiveVisualEngine;
    personalive_enabled?: boolean;
    tts_engine?: ColabOneLiveTtsEngine;
    voice_preset?: string;
    llm_mode?: ColabOneLiveLlmMode;
    local_llm_model_id?: string;
    director_mode?: ColabOneLiveDirectorMode;
    mic_mode?: ColabOneLiveMicMode;
    avatar_id?: string;
    target_fps?: number;
    resolution?: string;
  } | null;
  visual_engine?: ColabOneLiveVisualEngine;
  tts_engine?: ColabOneLiveTtsEngine;
  llm_mode?: ColabOneLiveLlmMode;
  director_mode?: ColabOneLiveDirectorMode;
  mic_mode?: ColabOneLiveMicMode;
  personalive_enabled?: boolean;
  avatar_id?: string;
  active_action_id?: string;
  active_card_id?: string;
  codec?: "h264" | "jpeg" | "fmp4" | string;
  started_at?: number | null;
  avatar_count?: number;
  driving_motion_count?: number;
  vram_budget?: ColabOneLiveVramBudget | null;
  telemetry?: ColabOneLiveTelemetry | null;
  companion?: ColabOneLiveCompanionStatus | null;
  error?: string;
}

export type ColabOneLiveCameraMode =
  "off" | "vision" | "motion" | "vision_motion";

export interface ColabOneLiveCompanionStatus {
  connected: boolean;
  device_label?: string;
  mic_active?: boolean;
  camera_mode?: ColabOneLiveCameraMode | string;
  camera_fps?: number;
  motion_energy?: number;
  vision_frame_ready?: boolean;
  connected_at?: number | null;
}

export interface ColabOneLiveCompanionTicketResult {
  code: string;
  expires_at: number;
  ttl_seconds?: number;
  companion_path?: string;
  companion_url: string;
  public_origin?: string;
  canvas_ready?: boolean;
  companion?: ColabOneLiveCompanionStatus | null;
}

export interface ColabOneLiveSessionTokenResult {
  token: string;
  ws_url: string;
  ws_path?: string;
  expires_at?: number;
  canvas_ready?: boolean;
  codec?: "h264" | "jpeg" | "fmp4" | string;
}

export interface ColabOneResetPreview {
  endpoint: string;
  active?: boolean;
  accelerator?: string;
  share_id?: string;
  share_label?: string;
  runtime_id?: string;
  gpu?: {
    name: string;
    total_mib: number;
    used_mib: number;
    util_percent?: number | null;
  };
  loaded_model?: string | null;
  loaded_model_name?: string;
  active_engine?: string | null;
  public_api_enabled?: boolean;
  comfyui_running?: boolean;
  comfyui_installed?: boolean;
  comfyui_canvas_enabled?: boolean;
  live_studio_running?: boolean;
  live_has_active_clients?: boolean;
  running_tasks_count?: number;
  queued_tasks_count?: number;
  downloaded_models_count?: number;
  downloaded_models_bytes?: number;
  reclaimable_disk_bytes?: number;
  disk_free_bytes?: number;
  disk_total_bytes?: number;
  outputs_count?: number;
  outputs_bytes?: number;
  unsaved_outputs_count?: number;
  unsaved_outputs_bytes?: number;
  drive_connected?: boolean;
  drive_pending?: number;
  drive_mode?: string;
  auto_export_pending?: boolean;
}

export interface ColabOneResetResult {
  id: string;
  endpoint: string;
  completed_at: number;
  keep_outputs: boolean;
  vram_before_mib: number;
  vram_after_mib: number;
  vram_freed_mib: number;
  disk_freed_bytes: number;
  cleared_outputs_count: number;
  cleaned_categories?: string[];
  warnings?: string[];
}

export type ColabOneReleaseMode = "idle" | "never" | "cu_limit";
export const COLABONE_DEFAULT_RELEASE_MODE: ColabOneReleaseMode = "idle";
export const COLABONE_DEFAULT_RELEASE_CU_LIMIT = 10 as const;
export const COLABONE_MIN_RELEASE_CU_LIMIT = 0.1 as const;
export const COLABONE_MAX_RELEASE_CU_LIMIT = 100000 as const;

export interface RuntimeStatus {
  public_api?: PublicAPIStatus;
  comfyui?: ComfyStatus;
  live_studio?: ColabOneLiveStudioStatus;
  active_engine?: "llama" | "comfyui" | "live_studio" | "llama+live_studio" | null;
  llm_engine?: ColabOneLlmEngineStatus | null;
  drive?: DriveStatus;
  drive_export_ready?: boolean;
  location?: InstanceLocation | null;
  id?: string;
  state: string;
  reconnecting?: boolean;
  resetting?: boolean;
  loaded_model?: string;
  gpu?: {
    name: string;
    total_mib: number;
    used_mib: number;
    compute_cap?: string;
    util_percent?: number | null;
    temp_c?: number | null;
    power_w?: number | null;
    power_limit_w?: number | null;
  };
  disk_free?: number;
  idle_remaining?: number;
  idle_minutes?: number;
  release_mode?: ColabOneReleaseMode;
  resources?: SystemResources;
  protocol?: number;
  service_revision?: string;
  api_model_aliases?: boolean;
  upgrade_available?: boolean;
  active_options?: {
    context_length?: number;
    temperature?: number;
    engine?: ColabOneEngineChoice;
    speculative_mode?: ColabOneSpeculativeChoice;
    kv_cache_mode?: ColabOneKvCacheChoice;
    parallel_slots?: number;
  };
  capabilities?: string[];
  idle?: {
    phase: string;
    remaining_seconds: number;
    countdown_seconds: number;
    idle_seconds: number;
    server_time: number;
    timeout_seconds?: number;
    release_mode?: ColabOneReleaseMode;
  };
  operation?: {
    active?: boolean;
    title?: string;
    detail?: string;
    progress?: number;
    cancellable?: boolean;
  } | null;
  deadline?: number;
  tasks?: TaskStatus[];
}
export interface AccountInstance {
  id: string;
  managed: boolean;
  active?: boolean;
  accelerator?: string;
  variant?: string;
  shape?: string;
  location?: InstanceLocation | null;
  state?: string;
  gpu_name?: string;
  vram_used_mib?: number;
  vram_total_mib?: number;
  disk_free?: number;
  loaded_model?: string;
  active_task?: string;
  drive_connected?: boolean;
  drive_pending?: number;
  resources?: SystemResources;
  source?: string;
  remote_colabone?: boolean;
  share_id?: string;
  share_label?: string;
}
export type MonitorSource =
  "none" | "local" | "remote_colabone" | "remote_readonly";
export interface MonitorOption {
  id: string;
  managed: boolean;
  active: boolean;
  accelerator: string;
  variant: string;
  shape: string;
  location?: InstanceLocation | null;
  gpu_name?: string;
  loaded_model?: string;
  source: Exclude<MonitorSource, "none">;
  state: string;
  share_id?: string;
  share_label?: string;
}
export interface MonitorSnapshot {
  mode: "auto" | "manual";
  endpoint: string;
  managed: boolean;
  source: MonitorSource;
  paused: boolean;
  error: string;
  runtime: RuntimeStatus;
  loaded_model_name: string;
  drive_connected: boolean;
  drive_free_bytes?: number | null;
  options: MonitorOption[];
}
export interface ColabOneCuUsageBucket {
  ts: number;
  duration: number;
  consumed: number;
  topup: number;
  balance_start?: number;
  balance_end?: number;
  has_balance: boolean;
  rate_avg: number;
  rate_max: number;
  active_seconds: number;
  max_instances: number;
  samples: number;
  estimated: boolean;
}

export interface ColabOneCuRunSummary {
  active: boolean;
  started_at: number;
  ended_at?: number;
  start_balance?: number;
  end_balance?: number;
  consumed: number;
  unsettled?: number;
  topup?: number;
  last_sample_at?: number;
  last_rate?: number;
  peak_rate?: number;
  max_instances?: number;
  samples?: number;
}

export type ColabOneCuPlanPreset =
  | "ultra_20x"
  | "ultra_5x"
  | "ai_pro"
  | "ai_plus"
  | "colab_pro_plus"
  | "colab_pro"
  | "custom"
  | "none";

export type ColabOneCuGrantSource =
  | "plan_backfill"
  | "plan_confirmed"
  | "plan_scheduled"
  | "detected_topup"
  | "manual_topup";

export type ColabOneCuExpiryUrgency = "none" | "healthy" | "warning" | "critical";

export interface ColabOneCuPlanConfig {
  preset: ColabOneCuPlanPreset | string;
  monthly_cu: number;
  start_date: string;
  auto_renew: boolean;
  validity_days?: number;
  configured_at?: number;
  updated_at?: number;
}

export interface ColabOneCuExpiryLot {
  id: string;
  source: ColabOneCuGrantSource | string;
  cycle_date?: string;
  grant_date: string;
  grant_ts?: number;
  amount: number;
  remaining_cu: number;
  used_cu: number;
  expires_date: string;
  days_left: number;
  confirmed: boolean;
  calibrated: boolean;
  pending_verify: boolean;
  exhausted: boolean;
  note?: string;
  urgency: ColabOneCuExpiryUrgency | string;
}

export interface ColabOneCuNextGrant {
  date: string;
  amount: number;
  days_until: number;
}

export interface ColabOneCuExpirySummary {
  configured: boolean;
  plan?: ColabOneCuPlanConfig | null;
  today_date: string;
  current_balance?: number;
  next_expiring?: ColabOneCuExpiryLot | null;
  next_grant?: ColabOneCuNextGrant | null;
  lots: ColabOneCuExpiryLot[];
  pending_lots: ColabOneCuExpiryLot[];
  active_batch_count: number;
  unattributed_cu: number;
  urgency: ColabOneCuExpiryUrgency | string;
}

export interface ColabOneCuUsageResponse {
  logged_in: boolean;
  bucket_seconds: number;
  retention_days: number;
  start: number;
  end: number;
  current_balance?: number;
  current_rate?: number;
  checked_at?: number;
  initial_balance?: number;
  earliest_ts?: number;
  latest_ts?: number;
  available_dates: string[];
  active_dates: string[];
  buckets: ColabOneCuUsageBucket[];
  cu_expiry?: ColabOneCuExpirySummary | null;
}

export interface ActivityEntry {
  id: number;
  time: number;
  source: string;
  level: "info" | "warning" | "error";
  message: string;
}
export interface ColabOneOperation {
  title: string;
  running: boolean;
  kind?: string;
  stage?: string;
  mode?: string;
  assign_mode?: ColabOneAssignMode | string;
  adopting?: boolean;
  endpoint?: string;
  interactive?: boolean;
  cancellable?: boolean;
  cancelling?: boolean;
  waiting_retry?: boolean;
  web_takeover_waiting?: boolean;
  web_takeover_url?: string;
  web_takeover_email?: string;
  retry_at?: number;
  attempt?: number;
  next_attempt?: number;
  total_attempts?: number;
  unlimited_attempts?: boolean;
  retry_kind?: "capacity" | "server_busy" | "timeout" | "network" | string;
  allocated?: boolean;
  gpu?: string;
  share_id?: string;
  timeout_seconds?: number;
}
export interface ColabOneReleaseForcePrompt {
  id: string;
  mode: "release_all" | "release";
  plan_id?: string;
  endpoints?: string[];
  partial?: boolean;
  endpoint?: string;
  failed_endpoint?: string;
  reason: string;
  timed_out?: boolean;
  timeout_seconds?: number;
  created_at?: number;
}
export interface ColabOneNotificationSystemView {
  enabled: boolean;
  supported: boolean;
}
export interface ColabOneNotificationTelegramView {
  enabled: boolean;
  configured: boolean;
  has_bot_token: boolean;
  masked_bot_token: string;
  chat_id: string;
  recipient_count?: number;
  api_base_url: string;
  has_proxy: boolean;
  masked_proxy_url: string;
  send_preview_image: boolean;
}
export interface ColabOneNotificationBarkView {
  enabled: boolean;
  configured: boolean;
  server_url: string;
  has_device_key: boolean;
  masked_device_key: string;
  recipient_count?: number;
  group: string;
  sound: string;
  level: string;
}
export interface ColabOneNotificationEmailView {
  enabled: boolean;
  configured: boolean;
  smtp_host: string;
  smtp_port: number;
  security: "tls" | "starttls" | "none" | string;
  username: string;
  has_password: boolean;
  from_address: string;
  from_name: string;
  to_addresses: string;
  recipient_count?: number;
  embed_preview_image: boolean;
}
export interface ColabOneNotificationSettings {
  notify_gpu: boolean;
  notify_task: boolean;
  notify_alert: boolean;
  system_only_when_unfocused: boolean;
  remote_only_when_unfocused: boolean;
  locale?: string;
  system: ColabOneNotificationSystemView;
  telegram: ColabOneNotificationTelegramView;
  bark: ColabOneNotificationBarkView;
  email: ColabOneNotificationEmailView;
}
export interface ColabOneMigrationCredentialsSummary {
  has_hf_token: boolean;
  has_assign_proxy: boolean;
  has_public_api: boolean;
  public_api_domain: string;
  has_comfy_canvas: boolean;
  comfy_canvas_domain: string;
  has_live_external_llm: boolean;
  has_notifications?: boolean;
  configured_count: number;
}
export interface ColabOneWorkflowShareSnapshotMeta {
  id: string;
  title: string;
  allowed_workflow_ids: string[];
  workflow_entry_ids?: string[];
  busy_other?: boolean;
  drive_export_ready?: boolean;
  local_api_drive_export_ready?: boolean;
  queue_supported?: boolean;
  queue_limit?: number;
  queue_pending?: number;
  queue_running_other?: boolean;
  host_auto_release_armed?: boolean;
  paused?: boolean;
  allow_gpu_use?: boolean;
  gpu_mode?: "shared" | "dedicated" | string;
  allow_gpu_start?: boolean;
  cu_limit?: number;
  cu_used?: number;
  cu_exhausted?: boolean;
  rate_per_hour?: number;
  allowed_gpus?: string[];
  preferred_gpu?: string;
  idle_minutes?: number;
  release_mode?: "idle" | "never" | string;
  can_never_release?: boolean;
  owns_active_gpu?: boolean;
  starting_by_this_share?: boolean;
  can_stop_gpu?: boolean;
  can_auto_release?: boolean;
  allow_external_api?: boolean;
  allow_host_api_keys?: boolean;
  can_download_output?: boolean;
  can_delete_output?: boolean;
  can_export_to_host_drive?: boolean;
  host_account_logged_in?: boolean;
}
export interface ColabOneAIProviderSummary {
  provider_id: "openai" | "volcengine" | string;
  configured: boolean;
  prompt_ready?: boolean;
  image_ready?: boolean;
  base_url: string;
  text_model: string;
  image_model: string;
  has_api_key: boolean;
  masked_api_key: string;
  using_host_key?: boolean;
  host_key_available?: boolean;
}

export interface ColabOneAIProvidersState {
  openai: ColabOneAIProviderSummary;
  volcengine: ColabOneAIProviderSummary;
}

export interface ColabOneFashionModelView {
  role: string;
  filename: string;
  mime: string;
  size: number;
  sha256: string;
  created_at: number;
  drive_file_id?: string;
}

export interface ColabOneFashionModelRecord {
  id: string;
  name: string;
  audience: string;
  style?: string;
  engine: string;
  prompt_zh?: string;
  prompt_en?: string;
  notes?: string;
  views: ColabOneFashionModelView[];
  created_at: number;
  updated_at: number;
  drive_synced?: boolean;
  drive_folder_id?: string;
}

export interface ColabOneFashionModelImageItem {
  id?: string;
  role: string;
  filename: string;
  mime: string;
  data_url: string;
  seed?: number;
  revised_prompt?: string;
}

export interface ColabOneOneShotWorkflowState {
  id: string;
  workflow_id: string;
  workflow_name: string;
  target_gpu: string;
  auto_release: boolean;
  state: "waiting_gpu" | "mounting_drive" | "uploading" | "submitting" | "failed";
  message: string;
  error: string;
  created_at?: number;
  updated_at?: number;
  started_new_gpu?: boolean;
}

export const COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS = 5 as const;
export const COLABONE_ACCOUNT_NOTE_MAX_LENGTH = 32 as const;

export interface ColabOneSavedAccount {
  id: string;
  email: string;
  name?: string;
  note?: string;
  active: boolean;
  account_type?: "free" | "pro" | "ultra" | "";
  persistent_login: boolean;
  drive_authorized: boolean;
  drive_headless: boolean;
  added_at?: number;
  last_used_at?: number;
}

export interface ColabOneSnapshot {
  active_endpoint?: string;
  share?: ColabOneWorkflowShareSnapshotMeta;
  monitor?: MonitorSnapshot;
  api_settings?: {
    mode: "named";
    domain: string;
    has_token: boolean;
    has_key: boolean;
    compaction_mode?: ColabOneCompactionMode;
    compaction_trigger_pct?: number;
    supports_compaction_v2?: boolean;
    reasoning_default_effort?: ColabOneReasoningEffortMode;
    reasoning_override_client?: boolean;
    supports_reasoning_policy?: boolean;
    supports_reasoning_policy_v2?: boolean;
  };
  comfy_canvas_settings?: {
    mode: "named";
    domain: string;
    has_token: boolean;
  };
  assign_proxy_settings?: {
    enabled: boolean;
    has_proxy: boolean;
    masked_url: string;
    has_auth: boolean;
  };
  notification_settings?: ColabOneNotificationSettings;
  notifications?: ColabOneNotificationSettings;
  logs: ActivityEntry[];
  runtime: RuntimeStatus;
  models: ModelSpec[];
  common_repos?: CommonRepo[];
  last_model_deploy?: ColabOneLastModelDeploy | null;
  hub_repo_meta?: Record<string, ColabOneHubRepoMeta>;
  workflows: WorkflowTemplate[];
  tts_engines?: ComfyTtsEngineSpec[];
  comfy_outputs: WorkflowOutput[];
  drive_outputs_status?: ColabOneDriveOutputsStatus;
  live_avatars?: ColabOneLiveAvatarManifest[];
  live_driving_motions?: ColabOneLiveDrivingMotionSpec[];
  live_catalog?: Record<string, unknown>;
  live_external_llm?: ColabOneLiveExternalLLMState;
  ai_providers?: ColabOneAIProvidersState;
  account: {
    logged_in: boolean;
    account_id?: string;
    name?: string;
    note?: string;
    /** User-selected label, not verified Google subscription or execution rights. */
    account_type?: "free" | "pro" | "ultra" | "";
    balance?: number;
    rate?: number;
    email?: string;
    assignments?: number;
    instances?: AccountInstance[];
    checked_at?: number;
    current_run?: ColabOneCuRunSummary | null;
    cu_expiry?: ColabOneCuExpirySummary | null;
  };
  saved_accounts?: ColabOneSavedAccount[];
  saved_accounts_max?: number;
  operation: null | ColabOneOperation;
  one_shot_workflow?: null | ColabOneOneShotWorkflowState;
  error: string;
  auth_url: string;
  drive_auth_hint?: string;
  release_force_prompt?: ColabOneReleaseForcePrompt | null;
  last_reset?: ColabOneResetResult | null;
  setup: {
    colab: boolean;
    drive: boolean;
    drive_authorized?: boolean;
    drive_headless?: boolean;
    drive_quota_reason?: string;
    public_api_quota_ready?: boolean;
    public_api_quota_reason?: string;
    drive_mode?: string;
    hf: boolean;
    persistent_login?: boolean;
    start_menu_shortcut?: boolean;
    desktop_shortcut?: boolean;
  };
  settings: {
    gpu: string;
    assign_mode?: ColabOneAssignMode;
    web_takeover_authuser?: string;
    idle_minutes: number;
    idle_countdown_seconds: number;
    release_mode?: ColabOneReleaseMode;
    release_cu_limit?: number;
    auto_drive: boolean;
    auto_start_public_api?: boolean;
    comfy_show_studio_tab?: boolean;
    comfy_show_live_tab?: boolean;
    comfy_show_builtin_workflows?: boolean;
    download_threads: number;
    assign_max_attempts?: number;
    assign_retry_interval_seconds?: number;
    assign_proxy_enabled?: boolean;
    allow_share_host_ai_keys?: boolean;
    locale?: string;
  };
}
export const COLABONE_DEFAULT_GPU = "G4" as const;
export type ColabOneAssignMode = "tunnel" | "public_api" | "web_takeover";
export const COLABONE_DEFAULT_ASSIGN_MODE: ColabOneAssignMode = "tunnel";
export const COLABONE_WEB_TAKEOVER_URL =
  "https://colab.research.google.com/#create=true" as const;
export const COLABONE_GOOGLE_CLOUD_CONSOLE_URL =
  "https://console.cloud.google.com/" as const;

export function normalizeColabOneWebTakeoverAuthUser(raw: unknown): {
  value: string;
  valid: boolean;
} {
  if (raw === null || raw === undefined) {
    return { value: "", valid: true };
  }
  let s: string;
  if (typeof raw === "number") {
    if (!Number.isFinite(raw) || Math.trunc(raw) !== raw) {
      return { value: "", valid: false };
    }
    s = String(raw);
  } else if (typeof raw === "string") {
    s = raw;
  } else {
    return { value: "", valid: false };
  }
  s = s.trim();
  if (!s) {
    return { value: "", valid: true };
  }
  s = s.replace(/^[?&]+/, "").trim();
  if (/^authuser=/i.test(s)) {
    s = s.slice("authuser=".length).trim();
    if (!s) {
      return { value: "", valid: false };
    }
  }
  if (/^\d{1,3}$/.test(s)) {
    const n = Number.parseInt(s, 10);
    if (!Number.isFinite(n) || n < 0 || n > 99) {
      return { value: "", valid: false };
    }
    return { value: String(n), valid: true };
  }
  if (
    s.length <= 128 &&
    /^[^\s\x00-\x1f\x7f@?#&/\\<>"']+@[^\s\x00-\x1f\x7f@?#&/\\<>"']+\.[^\s\x00-\x1f\x7f@?#&/\\<>"']+$/.test(
      s,
    )
  ) {
    const domain = s.split("@")[1] || "";
    if (!domain.startsWith(".") && !domain.endsWith(".")) {
      return { value: s, valid: true };
    }
  }
  return { value: "", valid: false };
}

export function buildColabOneWebTakeoverURL(authUser: unknown): string {
  const parsed = normalizeColabOneWebTakeoverAuthUser(authUser);
  if (!parsed.valid || !parsed.value) {
    return COLABONE_WEB_TAKEOVER_URL;
  }
  return `https://colab.research.google.com/?authuser=${encodeURIComponent(parsed.value)}#create=true`;
}

export function buildColabOneGoogleCloudConsoleURL(authUser: unknown): string {
  const parsed = normalizeColabOneWebTakeoverAuthUser(authUser);
  if (!parsed.valid || !parsed.value) {
    return COLABONE_GOOGLE_CLOUD_CONSOLE_URL;
  }
  return `https://console.cloud.google.com/?authuser=${encodeURIComponent(parsed.value)}`;
}

export function normalizeColabOneAssignMode(raw: unknown): ColabOneAssignMode {
  if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (
      trimmed === "tunnel" ||
      trimmed === "public_api" ||
      trimmed === "web_takeover"
    ) {
      return trimmed;
    }
  }
  return COLABONE_DEFAULT_ASSIGN_MODE;
}
export const COLABONE_ASSIGN_MAX_ATTEMPTS_UNLIMITED = 0 as const;
export const COLABONE_DEFAULT_ASSIGN_MAX_ATTEMPTS =
  COLABONE_ASSIGN_MAX_ATTEMPTS_UNLIMITED;
export const COLABONE_DEFAULT_FINITE_ASSIGN_MAX_ATTEMPTS = 30 as const;
export const COLABONE_MIN_ASSIGN_MAX_ATTEMPTS = 1 as const;
export const COLABONE_MAX_ASSIGN_MAX_ATTEMPTS = 100 as const;

export const COLABONE_ASSIGN_RETRY_INTERVAL_EXPONENTIAL = 0 as const;
export const COLABONE_DEFAULT_ASSIGN_RETRY_INTERVAL_SECONDS =
  COLABONE_ASSIGN_RETRY_INTERVAL_EXPONENTIAL;
export const COLABONE_DEFAULT_CUSTOM_ASSIGN_RETRY_INTERVAL_SECONDS = 10 as const;
export const COLABONE_MIN_ASSIGN_RETRY_INTERVAL_SECONDS = 1 as const;
export const COLABONE_MAX_ASSIGN_RETRY_INTERVAL_SECONDS = 300 as const;

export type ColabOneAssignRetryMode = "unlimited" | "limited";
export type ColabOneAssignRetryIntervalMode = "exponential" | "fixed";

export function isColabOneAssignAttemptsUnlimited(
  attempts: number | null | undefined,
): boolean {
  return (
    attempts === undefined ||
    attempts === null ||
    attempts === COLABONE_ASSIGN_MAX_ATTEMPTS_UNLIMITED
  );
}

export function isColabOneAssignRetryIntervalExponential(
  seconds: number | null | undefined,
): boolean {
  return (
    seconds === undefined ||
    seconds === null ||
    seconds === COLABONE_ASSIGN_RETRY_INTERVAL_EXPONENTIAL
  );
}

export function normalizeColabOneFiniteAssignAttempts(
  raw: unknown,
): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  const rounded = Math.round(num);
  return Math.min(
    COLABONE_MAX_ASSIGN_MAX_ATTEMPTS,
    Math.max(COLABONE_MIN_ASSIGN_MAX_ATTEMPTS, rounded),
  );
}

export function normalizeColabOneAssignAttempts(raw: unknown): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  const rounded = Math.round(num);
  if (rounded === COLABONE_ASSIGN_MAX_ATTEMPTS_UNLIMITED) {
    return COLABONE_ASSIGN_MAX_ATTEMPTS_UNLIMITED;
  }
  return Math.min(
    COLABONE_MAX_ASSIGN_MAX_ATTEMPTS,
    Math.max(COLABONE_MIN_ASSIGN_MAX_ATTEMPTS, rounded),
  );
}

export function normalizeColabOneCustomAssignRetryInterval(
  raw: unknown,
): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  const rounded = Math.round(num);
  return Math.min(
    COLABONE_MAX_ASSIGN_RETRY_INTERVAL_SECONDS,
    Math.max(COLABONE_MIN_ASSIGN_RETRY_INTERVAL_SECONDS, rounded),
  );
}

export function normalizeColabOneAssignRetryInterval(
  raw: unknown,
): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  const rounded = Math.round(num);
  if (rounded === COLABONE_ASSIGN_RETRY_INTERVAL_EXPONENTIAL) {
    return COLABONE_ASSIGN_RETRY_INTERVAL_EXPONENTIAL;
  }
  return Math.min(
    COLABONE_MAX_ASSIGN_RETRY_INTERVAL_SECONDS,
    Math.max(COLABONE_MIN_ASSIGN_RETRY_INTERVAL_SECONDS, rounded),
  );
}

export const createColabOneDefaultNotificationSettings =
  (): ColabOneNotificationSettings => ({
    notify_gpu: true,
    notify_task: true,
    notify_alert: true,
    system_only_when_unfocused: true,
    remote_only_when_unfocused: false,
    system: {
      enabled: true,
      supported: true,
    },
    telegram: {
      enabled: false,
      configured: false,
      has_bot_token: false,
      masked_bot_token: "",
      chat_id: "",
      recipient_count: 0,
      api_base_url: "",
      has_proxy: false,
      masked_proxy_url: "",
      send_preview_image: true,
    },
    bark: {
      enabled: false,
      configured: false,
      server_url: "https://api.day.app",
      has_device_key: false,
      masked_device_key: "",
      recipient_count: 0,
      group: "ColabOne",
      sound: "",
      level: "",
    },
    email: {
      enabled: false,
      configured: false,
      smtp_host: "",
      smtp_port: 465,
      security: "tls",
      username: "",
      has_password: false,
      from_address: "",
      from_name: "ColabOne",
      to_addresses: "",
      recipient_count: 0,
      embed_preview_image: true,
    },
  });

export const createColabOneSnapshot = (): ColabOneSnapshot => ({
  active_endpoint: "",
  logs: [],
  runtime: { state: "stopped" },
  models: [],
  common_repos: [],
  last_model_deploy: null,
  hub_repo_meta: {},
  workflows: [],
  tts_engines: [],
  comfy_outputs: [],
  account: { logged_in: false },
  saved_accounts: [],
  saved_accounts_max: COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS,
  operation: null,
  one_shot_workflow: null,
  error: "",
  auth_url: "",
  drive_auth_hint: "",
  release_force_prompt: null,
  last_reset: null,
  setup: { colab: false, drive: false, drive_authorized: false, hf: false },
  assign_proxy_settings: {
    enabled: false,
    has_proxy: false,
    masked_url: "",
    has_auth: false,
  },
  notification_settings: createColabOneDefaultNotificationSettings(),
  settings: {
    gpu: COLABONE_DEFAULT_GPU,
    assign_mode: COLABONE_DEFAULT_ASSIGN_MODE,
    web_takeover_authuser: "",
    idle_minutes: 30,
    idle_countdown_seconds: 60,
    release_mode: COLABONE_DEFAULT_RELEASE_MODE,
    release_cu_limit: COLABONE_DEFAULT_RELEASE_CU_LIMIT,
    auto_drive: true,
    auto_start_public_api: true,
    comfy_show_studio_tab: true,
    comfy_show_live_tab: false,
    comfy_show_builtin_workflows: false,
    download_threads: 16,
    assign_max_attempts: COLABONE_DEFAULT_ASSIGN_MAX_ATTEMPTS,
    assign_retry_interval_seconds:
      COLABONE_DEFAULT_ASSIGN_RETRY_INTERVAL_SECONDS,
    assign_proxy_enabled: false,
    allow_share_host_ai_keys: false,
  },
});
export const COLABONE_STATUS_LABELS: Record<string, string> = {
  get stopped() {
    return t("status.stopped");
  },
  get starting() {
    return t("status.starting");
  },
  get connecting() {
    return t("monitor.badgeConnecting");
  },
  get ready() {
    return t("status.ready");
  },
  get running() {
    return t("comfy.tagRunning");
  },
  get disconnected() {
    return t("status.disconnected");
  },
  get releasing() {
    return t("status.releasing");
  },
  get failed() {
    return t("status.failed");
  },
};
export const COLABONE_AUTO_API_MODEL_ID = "colabone/auto";

const COLABONE_QUANT_TAG_PATTERNS = [
  /(?<![A-Za-z0-9])(UD-(?:IQ|TQ|Q)[1-8](?:_[01K](?:_[A-Za-z0-9]+)?|_[A-Za-z]{1,4})?)(?![A-Za-z0-9])/i,
  /(?<![A-Za-z0-9])((?:IQ|TQ|Q)[1-8](?:_[01K](?:_[A-Za-z0-9]+)?|_[A-Za-z]{1,4}))(?![A-Za-z0-9])/i,
  /(?<![A-Za-z0-9])(EXL3|MXFP4(?:_MOE)?|NVFP4|MXFP8|FP8(?:_E4M3(?:FN)?|_E5M2)?|BF16|FP16|F16|F32)(?![A-Za-z0-9])/i,
  /(?<![A-Za-z0-9])(Q[2-8])(?![A-Za-z0-9])/i,
];

export function colabOneModelApiId(
  model?: Pick<ModelSpec, "id" | "api_id"> | null,
): string {
  return model?.api_id?.trim() || model?.id?.trim() || "";
}

export function colabOneModelQuantTag(
  model?: Pick<ModelSpec, "description" | "files"> | null,
): string {
  const candidates = [model?.description || "", model?.files?.[0]?.path || ""];
  for (const raw of candidates) {
    if (!raw) continue;
    const text = raw.replace(/(?:[-_]\d{5}-of-\d{5})?\.gguf$/i, "");
    for (const pattern of COLABONE_QUANT_TAG_PATTERNS) {
      const m = text.match(pattern);
      if (m?.[1]) return m[1].toUpperCase();
    }
  }
  return "";
}

export function colabOneModelBlockingTask(state: ColabOneSnapshot) {
  return state.runtime.tasks?.find(
    (task) =>
      (task.state === "running" || task.state === "queued") &&
      !["public_chat", "public_responses", "public_messages", "public_compact"].includes(task.kind),
  );
}

export function canColabOneLoadModel(
  model: ModelSpec,
  state: ColabOneSnapshot,
) {
  return (
    state.runtime.state === "ready" &&
    model.downloaded &&
    !state.operation &&
    !colabOneModelBlockingTask(state)
  );
}

export type ColabOneRuntimeUpgradeKind = "none" | "protocol" | "optional";

export interface ColabOneRuntimeUpgradeState {
  visible: boolean;
  kind: ColabOneRuntimeUpgradeKind;
  dismissible: boolean;
  dismissKey: string;
  message: string;
  canUpgrade: boolean;
  needsConfirm: boolean;
  activeItems: string[];
  disabledReason: string;
}

export function evaluateColabOneRuntimeUpgrade(
  state: ColabOneSnapshot,
): ColabOneRuntimeUpgradeState {
  const runtime = state.runtime;
  if (runtime.state !== "ready") {
    return {
      visible: false,
      kind: "none",
      dismissible: false,
      dismissKey: "",
      message: "",
      canUpgrade: false,
      needsConfirm: false,
      activeItems: [],
      disabledReason: "",
    };
  }

  const protocol = runtime.protocol || 0;
  const kind: ColabOneRuntimeUpgradeKind =
    protocol < 7
      ? "protocol"
      : runtime.upgrade_available
        ? "optional"
        : "none";

  if (kind === "none") {
    return {
      visible: false,
      kind: "none",
      dismissible: false,
      dismissKey: "",
      message: "",
      canUpgrade: false,
      needsConfirm: false,
      activeItems: [],
      disabledReason: "",
    };
  }

  const hasRunningTask = Boolean(
    runtime.tasks?.some((item) => item.state === "running" || item.state === "queued"),
  );
  const hasLoadedModel = Boolean(
    runtime.loaded_model ||
      runtime.active_engine === "llama" ||
      runtime.active_engine === "llama+live_studio",
  );
  const hasPublicApi = Boolean(
    runtime.public_api?.enabled ||
      ["starting", "ready", "reconnecting"].includes(
        runtime.public_api?.state || "",
      ),
  );
  const hasActiveComfy = Boolean(
    runtime.active_engine === "comfyui" ||
      runtime.comfyui?.running ||
      ["starting", "running", "ready"].includes(runtime.comfyui?.state || "") ||
      runtime.comfyui?.canvas?.enabled ||
      ["starting", "ready", "reconnecting"].includes(
        runtime.comfyui?.canvas?.state || "",
      ),
  );
  const hasActiveLiveStudio = Boolean(
    runtime.active_engine === "live_studio" ||
      runtime.active_engine === "llama+live_studio" ||
      runtime.live_studio?.running ||
      ["starting", "ready", "stopping"].includes(
        runtime.live_studio?.state || "",
      ),
  );
  const hasOtherEngine = Boolean(
    runtime.active_engine &&
      runtime.active_engine !== "llama" &&
      runtime.active_engine !== "comfyui" &&
      runtime.active_engine !== "live_studio" &&
      runtime.active_engine !== "llama+live_studio",
  );

  const loadedModelName =
    state.models.find(
      (m) => m.loaded || (runtime.loaded_model && m.id === runtime.loaded_model),
    )?.name ||
    runtime.loaded_model ||
    "";

  const activeItems: string[] = [];
  if (hasRunningTask) {
    activeItems.push(t("status.upgradeActiveTask"));
  }
  if (hasLoadedModel) {
    activeItems.push(
      loadedModelName
        ? t("status.upgradeActiveModel", { name: loadedModelName })
        : t("status.upgradeActiveModelGeneric"),
    );
  }
  if (hasPublicApi) {
    activeItems.push(t("status.upgradeActiveApi"));
  }
  if (hasActiveComfy) {
    activeItems.push(t("status.upgradeActiveComfy"));
  }
  if (hasActiveLiveStudio || hasOtherEngine) {
    activeItems.push(t("status.upgradeActiveEngine"));
  }

  const needsConfirm = activeItems.length > 0;
  const disabledReason = state.operation
    ? t("status.upgradeBlockedOperation")
    : "";

  let message: string;
  if (kind === "protocol") {
    message = t("status.upgradeBanner");
  } else if (state.operation) {
    message = t("status.upgradeOptionalBlockedTask");
  } else if (needsConfirm) {
    message = t("status.upgradeOptionalReadyWithConfirm");
  } else {
    message = t("status.upgradeOptionalReady");
  }

  const dismissKey = `${kind}::${runtime.id || "default"}::${runtime.service_revision || protocol}`;

  return {
    visible: true,
    kind,
    dismissible: kind === "optional",
    dismissKey,
    message,
    canUpgrade: !disabledReason,
    needsConfirm,
    activeItems,
    disabledReason,
  };
}

// ---------------------------------------------------------------------------
// Global Cross-Workflow Audio Asset Library & Universal Audio Extract Studio
// ---------------------------------------------------------------------------

export type ColabOneAudioAssetCategory =
  | "voice_clone"
  | "bgm"
  | "sfx"
  | "instrument"
  | "dialogue";

export type ColabOneAudioAssetGender = "male" | "female" | "mixed" | "unknown";

export type ColabOneAudioAssetLanguage = "zh" | "ja" | "en" | "ko" | "other";

export interface ColabOneAudioAssetRecord {
  id: string;
  name: string;
  category: ColabOneAudioAssetCategory;
  tags: string[];
  language?: ColabOneAudioAssetLanguage | string;
  gender?: ColabOneAudioAssetGender | string;
  emotion?: string;
  ref_text?: string;
  notes?: string;
  duration_sec?: number;
  sample_rate?: number;
  channels?: number;
  snr_db?: number;
  f0_median_hz?: number;
  is_golden_clip?: boolean;
  source_workflow_id?: string;
  source_task_id?: string;
  source_label?: string;
  filename: string;
  mime: string;
  size: number;
  sha256: string;
  created_at: number;
  updated_at: number;
  drive_synced?: boolean;
  drive_folder_id?: string;
  drive_file_id?: string;
}

export interface ColabOneAudioLibraryListResponse {
  ok: boolean;
  items: ColabOneAudioAssetRecord[];
  counts: Record<string, number>;
  total: number;
  max_count: number;
  can_drive_sync: boolean;
  uploaded?: number;
  downloaded?: number;
}

export interface ColabOneAudioLibraryAssetPayload {
  ok: boolean;
  item: ColabOneAudioAssetRecord;
  id: string;
  filename: string;
  mime: string;
  size: number;
  data: string;
  data_url: string;
}

export interface ColabOneAudioExtractPoint {
  x: number;
  y: number;
  label: 0 | 1;
}

export interface ColabOneAudioExtractVisualPrompt {
  mode: "none" | "face_cards" | "sam3_canvas";
  frame_sec: number;
  points: ColabOneAudioExtractPoint[];
  box?: [number, number, number, number] | null;
  text_hint?: string;
  face_track_ids?: string[];
  face_bboxes?: Array<[number, number, number, number]>;
}

export interface ColabOneAudioExtractFaceCard {
  face_id: string;
  label: string;
  thumbnail_data_url: string;
  representative_time_sec: number;
  bbox: [number, number, number, number];
  appearances: number[];
  count: number;
}

export interface ColabOneAudioExtractKeyframe {
  index: number;
  time_sec: number;
  data_url: string;
}

export interface ColabOneAudioExtractProbeResult {
  ok: boolean;
  media_input_id: string;
  filename: string;
  duration_sec: number;
  has_video: boolean;
  has_audio: boolean;
  width: number;
  height: number;
  fps: number;
  sample_rate: number;
  channels: number;
  keyframes: ColabOneAudioExtractKeyframe[];
  faces: ColabOneAudioExtractFaceCard[];
}

export interface ColabOneAudioExtractSam3PreviewResult {
  ok: boolean;
  gated_required?: boolean;
  repo?: string;
  error?: string;
  frame_data_url?: string;
  mask_data_url?: string;
  bbox?: [number, number, number, number];
  coverage?: number;
  score?: number;
  width?: number;
  height?: number;
}

export interface ColabOneAudioExtractStemMeta {
  output_id: string;
  stem_key: string;
  filename: string;
  label: string;
  category: ColabOneAudioAssetCategory;
  gender?: ColabOneAudioAssetGender | string;
  f0_median_hz?: number;
  language?: string;
  emotion?: string;
  ref_text?: string;
  duration_sec?: number;
  sample_rate?: number;
  channels?: number;
  snr_db?: number;
  is_golden_clip?: boolean;
  parent_speaker_id?: string;
  similarity?: number;
  engine_used?: string;
  mime?: string;
  size?: number;
}

export interface ColabOneAudioExtractGatedModelInfo {
  id: string;
  name: string;
  repo: string;
  url: string;
  gated: string;
  purpose: string;
}

export interface ColabOneAudioExtractCapabilities {
  ok: boolean;
  gpu_ready: boolean;
  remote_supported: boolean;
  hf_token_ready: boolean;
  gated_models: ColabOneAudioExtractGatedModelInfo[];
}

export interface ColabOneAudioExtractCacheGroup {
  id: string;
  label: string;
  path: string;
  exists: boolean;
  size_bytes: number;
  size_mib: number;
}
