<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import {
  PhArrowClockwise,
  PhCircleNotch,
  PhCornersIn,
  PhCornersOut,
  PhFastForward,
  PhFilmSlate,
  PhPause,
  PhPictureInPicture,
  PhPlay,
  PhRewind,
  PhSkipBack,
  PhSkipForward,
  PhSpeakerSimpleHigh,
  PhSpeakerSimpleLow,
  PhSpeakerSimpleSlash,
  PhWarningCircle,
} from "@phosphor-icons/vue";
import {
  COLABONE_VIDEO_DEFAULT_FRAME_STEP,
  COLABONE_VIDEO_MAX_RATE,
  COLABONE_VIDEO_MIN_RATE,
  COLABONE_VIDEO_RATES,
  clampColabOneVideoTime,
  classifyColabOneVideoAspect,
  computeColabOnePosterFrameTime,
  describeColabOneMediaError,
  formatColabOneVideoDuration,
  formatColabOneVideoRate,
  formatColabOneVideoResolution,
  formatColabOneVideoTime,
  getColabOneBufferedSegments,
  isColabOneEditableTarget,
  isColabOneVideoArrowConflictTarget,
  isColabOneVideoSpaceConflictTarget,
  loadColabOneVideoPrefs,
  saveColabOneVideoPrefs,
  shouldColabOneVideoShowBuffering,
  stepColabOneVideoRate,
  teardownColabOneVideoElement,
  type ColabOneBufferedSegment,
  type ColabOneVideoMetadata,
  type ColabOneVideoPrefs,
} from "./colabOneVideoPlayer";
import { t } from "./i18n";

type ColabOneWebkitVideoElement = HTMLVideoElement & {
  webkitSupportsFullscreen?: boolean;
  webkitDisplayingFullscreen?: boolean;
  webkitEnterFullscreen?: () => void;
  webkitExitFullscreen?: () => void;
};

defineOptions({
  name: "ColabOneVideoPlayer",
});

const props = withDefaults(
  defineProps<{
    src: string;
    loading?: boolean;
    loadingText?: string;
    error?: string;
    emptyText?: string;
    allowDownload?: boolean;
    avoidBlackFirstFrame?: boolean;
    autoplay?: boolean;
    keyboardActive?: boolean;
    arrowKeysSeek?: boolean;
    compact?: boolean;
    testIdPrefix?: string;
  }>(),
  {
    loading: false,
    loadingText: "",
    error: "",
    emptyText: "",
    allowDownload: true,
    avoidBlackFirstFrame: false,
    autoplay: false,
    keyboardActive: true,
    arrowKeysSeek: true,
    compact: false,
    testIdPrefix: "colabone-video-player",
  },
);

const emit = defineEmits<{
  retry: [];
  error: [message: string];
  metadata: [info: ColabOneVideoMetadata];
  play: [];
  pause: [];
  ended: [];
}>();

const initialPrefs = loadColabOneVideoPrefs();

const rootRef = ref<HTMLElement | null>(null);
const videoRef = ref<HTMLVideoElement | null>(null);
const scrubberRef = ref<HTMLElement | null>(null);
const rateWrapRef = ref<HTMLElement | null>(null);

const reloadNonce = ref(0);
const isPlaying = ref(false);
const isBuffering = ref(false);
const isFullscreen = ref(false);
const isPiP = ref(false);
const internalError = ref("");

const currentTime = ref(0);
const duration = ref(0);
const isDurationNonFinite = ref(false);
const videoWidth = ref(0);
const videoHeight = ref(0);
const bufferedSegments = ref<ColabOneBufferedSegment[]>([]);

const volume = ref(initialPrefs.volume);
const muted = ref(initialPrefs.muted);
const playbackRate = ref(initialPrefs.rate);
let lastNonZeroVolume = initialPrefs.volume > 0 ? initialPrefs.volume : 1;

const isScrubbing = ref(false);
const scrubTime = ref(0);
const isHoveringScrub = ref(false);
const hoverPercent = ref(0);
const hoverTime = ref(0);

const rateMenuOpen = ref(false);
const hudMessage = ref("");

const posterFrameTarget = ref<number | null>(null);
let hasAppliedPosterFrame = false;
let hasAttemptedAutoplayForSrc = false;
let activeScrubPointerId: number | null = null;
let resumeAfterScrub = false;

let bufferingTimer: number | null = null;
let hudTimer: number | null = null;
let clickTimer: number | null = null;
let scrubThrottleTimer: number | null = null;
let lastScrubCommitAt = 0;

const hasSource = computed(() => Boolean(props.src && props.src.trim()));
const effectiveSrc = computed(() => (hasSource.value ? props.src : undefined));
const displayError = computed(() => props.error || internalError.value);
const resolvedLoadingText = computed(
  () => props.loadingText || t("videoPlayer.loading"),
);
const resolvedEmptyText = computed(
  () => props.emptyText || t("videoPlayer.empty"),
);
const controlsDisabled = computed(
  () => !hasSource.value || props.loading || Boolean(displayError.value),
);

const displayTime = computed(() => {
  if (isScrubbing.value) {
    return scrubTime.value;
  }
  if (
    posterFrameTarget.value !== null &&
    !isPlaying.value &&
    Math.abs(currentTime.value - posterFrameTarget.value) < 0.25
  ) {
    return 0;
  }
  return currentTime.value;
});

const progressPercent = computed(() => {
  if (
    isDurationNonFinite.value ||
    !Number.isFinite(duration.value) ||
    duration.value <= 0
  ) {
    return 0;
  }
  return Math.max(0, Math.min(100, (displayTime.value / duration.value) * 100));
});

const ariaValuenow = computed(() =>
  Math.max(0, Math.round(Number.isFinite(displayTime.value) ? displayTime.value : 0)),
);

const ariaValuemax = computed(() => {
  const safeDur =
    !isDurationNonFinite.value && Number.isFinite(duration.value) && duration.value > 0
      ? Math.round(duration.value)
      : 0;
  return Math.max(safeDur, ariaValuenow.value);
});

const formattedCurrentTime = computed(() =>
  formatColabOneVideoTime(displayTime.value),
);
const formattedDuration = computed(() =>
  formatColabOneVideoDuration(duration.value, isDurationNonFinite.value),
);
const formattedHoverTime = computed(() =>
  formatColabOneVideoTime(hoverTime.value),
);
const resolutionLabel = computed(() =>
  formatColabOneVideoResolution(videoWidth.value, videoHeight.value),
);
const formattedRate = computed(() =>
  formatColabOneVideoRate(playbackRate.value),
);

const effectiveVolume = computed(() => (muted.value ? 0 : volume.value));
const volumeSliderStyle = computed(() => ({
  "--co-vp-vol-pct": `${Math.round(effectiveVolume.value * 100)}%`,
}));

const supportsPiP = computed(() => {
  if (typeof document === "undefined") {
    return false;
  }
  const doc = document as Document & { pictureInPictureEnabled?: boolean };
  return Boolean(doc.pictureInPictureEnabled);
});

const showCenterPlayBadge = computed(
  () =>
    !isPlaying.value &&
    hasSource.value &&
    !props.loading &&
    !displayError.value &&
    !isBuffering.value,
);

function clearBuffering(): void {
  if (bufferingTimer !== null) {
    window.clearTimeout(bufferingTimer);
    bufferingTimer = null;
  }
  isBuffering.value = false;
}

function scheduleBuffering(): void {
  const v = videoRef.value;
  if (!hasSource.value || props.loading || displayError.value) {
    return;
  }
  if (!shouldColabOneVideoShowBuffering(v)) {
    return;
  }
  if (bufferingTimer !== null || isBuffering.value) {
    return;
  }
  bufferingTimer = window.setTimeout(() => {
    bufferingTimer = null;
    const cur = videoRef.value;
    if (
      hasSource.value &&
      !props.loading &&
      !displayError.value &&
      shouldColabOneVideoShowBuffering(cur)
    ) {
      isBuffering.value = true;
    }
  }, 250);
}

function showHud(message: string): void {
  if (!message) return;
  hudMessage.value = message;
  if (hudTimer !== null) {
    window.clearTimeout(hudTimer);
  }
  hudTimer = window.setTimeout(() => {
    hudTimer = null;
    hudMessage.value = "";
  }, 700);
}

function clearScrubThrottle(): void {
  if (scrubThrottleTimer !== null) {
    window.clearTimeout(scrubThrottleTimer);
    scrubThrottleTimer = null;
  }
}

function clearAllTransientTimers(): void {
  clearBuffering();
  clearScrubThrottle();
  if (hudTimer !== null) {
    window.clearTimeout(hudTimer);
    hudTimer = null;
  }
  if (clickTimer !== null) {
    window.clearTimeout(clickTimer);
    clickTimer = null;
  }
}

function applyPrefsToVideo(): void {
  const video = videoRef.value;
  if (!video) return;
  try {
    video.volume = volume.value;
    video.muted = muted.value;
    video.defaultPlaybackRate = playbackRate.value;
    video.playbackRate = playbackRate.value;
  } catch {
    // Non-fatal in restricted media states
  }
}

function syncBufferedRanges(): void {
  const video = videoRef.value;
  if (!video) {
    bufferedSegments.value = [];
    return;
  }
  const dur = Number.isFinite(video.duration) ? video.duration : duration.value;
  bufferedSegments.value = getColabOneBufferedSegments(video.buffered, dur);
}

function resetMediaState(): void {
  clearAllTransientTimers();
  internalError.value = "";
  isPlaying.value = false;
  isBuffering.value = false;
  isScrubbing.value = false;
  isHoveringScrub.value = false;
  activeScrubPointerId = null;
  resumeAfterScrub = false;
  currentTime.value = 0;
  scrubTime.value = 0;
  duration.value = 0;
  isDurationNonFinite.value = false;
  videoWidth.value = 0;
  videoHeight.value = 0;
  bufferedSegments.value = [];
  posterFrameTarget.value = null;
  hasAppliedPosterFrame = false;
  hasAttemptedAutoplayForSrc = false;
  rateMenuOpen.value = false;
}

async function play(): Promise<void> {
  const video = videoRef.value;
  if (!video || !hasSource.value || props.loading || displayError.value) {
    return;
  }
  if (
    posterFrameTarget.value !== null &&
    Math.abs(video.currentTime - posterFrameTarget.value) < 0.25
  ) {
    posterFrameTarget.value = null;
    try {
      video.currentTime = 0;
      currentTime.value = 0;
    } catch {
      // Non-fatal
    }
  }
  applyPrefsToVideo();
  try {
    await video.play();
  } catch {
    // Ignore autoplay/abort rejections gracefully
  }
}

function pause(): void {
  const video = videoRef.value;
  if (!video) return;
  try {
    video.pause();
  } catch {
    // Non-fatal
  }
}

function togglePlay(): void {
  const video = videoRef.value;
  if (!video || controlsDisabled.value) {
    return;
  }
  if (video.paused || video.ended) {
    void play();
  } else {
    pause();
  }
}

function commitVideoTime(targetSeconds: number): number {
  const video = videoRef.value;
  if (!video) return 0;
  const dur = Number.isFinite(video.duration) ? video.duration : duration.value;
  const clamped = clampColabOneVideoTime(targetSeconds, dur);
  posterFrameTarget.value = null;
  try {
    video.currentTime = clamped;
    currentTime.value =
      video.readyState > 0 && Number.isFinite(video.currentTime)
        ? video.currentTime
        : clamped;
  } catch {
    currentTime.value = clamped;
  }
  return currentTime.value;
}

function seekBy(deltaSeconds: number): void {
  const video = videoRef.value;
  if (!video || controlsDisabled.value || !Number.isFinite(deltaSeconds)) {
    return;
  }
  const base = isScrubbing.value ? scrubTime.value : displayTime.value;
  commitVideoTime(base + deltaSeconds);
  const absVal = Math.abs(deltaSeconds);
  const rounded = Number.isInteger(absVal)
    ? String(absVal)
    : absVal.toFixed(1);
  showHud(deltaSeconds >= 0 ? `+${rounded}s` : `-${rounded}s`);
}

function seekToStart(): void {
  const video = videoRef.value;
  if (!video || controlsDisabled.value) {
    return;
  }
  commitVideoTime(0);
  showHud(t("videoPlayer.restartFromStart"));
}

function stepFrame(frames: number): void {
  const video = videoRef.value;
  if (
    !video ||
    controlsDisabled.value ||
    !Number.isFinite(frames) ||
    frames === 0
  ) {
    return;
  }
  if (!video.paused) {
    pause();
  }
  const base = isScrubbing.value ? scrubTime.value : displayTime.value;
  const delta = frames * COLABONE_VIDEO_DEFAULT_FRAME_STEP;
  commitVideoTime(base + delta);
  showHud(
    frames > 0 ? t("videoPlayer.nextFrame") : t("videoPlayer.prevFrame"),
  );
}

function setRate(rate: number): void {
  if (!Number.isFinite(rate)) return;
  const clamped = Math.max(
    COLABONE_VIDEO_MIN_RATE,
    Math.min(COLABONE_VIDEO_MAX_RATE, rate),
  );
  playbackRate.value = clamped;
  const video = videoRef.value;
  if (video) {
    try {
      video.defaultPlaybackRate = clamped;
      video.playbackRate = clamped;
    } catch {
      // Non-fatal
    }
  }
  saveColabOneVideoPrefs({ rate: clamped });
  rateMenuOpen.value = false;
  showHud(formatColabOneVideoRate(clamped));
}

function toggleMute(): void {
  if (muted.value || volume.value <= 0) {
    muted.value = false;
    if (volume.value <= 0) {
      volume.value = lastNonZeroVolume > 0 ? lastNonZeroVolume : 1;
    }
    applyPrefsToVideo();
    saveColabOneVideoPrefs({ muted: false, volume: volume.value });
    showHud(t("videoPlayer.unmuted"));
  } else {
    lastNonZeroVolume = volume.value;
    muted.value = true;
    applyPrefsToVideo();
    saveColabOneVideoPrefs({ muted: true });
    showHud(t("videoPlayer.muted"));
  }
}

function handleVolumeInput(event: Event): void {
  const input = event.target as HTMLInputElement | null;
  if (!input) return;
  const parsed = Number(input.value);
  if (!Number.isFinite(parsed)) return;
  const nextVolume = Math.max(0, Math.min(1, parsed));
  volume.value = nextVolume;
  if (nextVolume > 0) {
    lastNonZeroVolume = nextVolume;
    muted.value = false;
  } else {
    muted.value = true;
  }
  applyPrefsToVideo();
  saveColabOneVideoPrefs({ volume: nextVolume, muted: muted.value });
}

function getFullscreenElement(): Element | null {
  if (typeof document === "undefined") return null;
  const doc = document as Document & { webkitFullscreenElement?: Element | null };
  return doc.fullscreenElement ?? doc.webkitFullscreenElement ?? null;
}

function isWebkitVideoFullscreen(): boolean {
  const video = videoRef.value as ColabOneWebkitVideoElement | null;
  return Boolean(video?.webkitDisplayingFullscreen);
}

function canUseWebkitVideoFullscreen(
  video: ColabOneWebkitVideoElement | null,
): boolean {
  if (!video || typeof video.webkitEnterFullscreen !== "function") {
    return false;
  }
  return video.webkitSupportsFullscreen !== false;
}

async function toggleFullscreen(): Promise<void> {
  const root = rootRef.value as
    | (HTMLElement & { webkitRequestFullscreen?: () => Promise<void> | void })
    | null;
  const video = videoRef.value as ColabOneWebkitVideoElement | null;
  if (!root || typeof document === "undefined") return;
  const doc = document as Document & {
    webkitExitFullscreen?: () => Promise<void> | void;
  };
  try {
    const active = getFullscreenElement();
    if (active === root || (active && root.contains(active))) {
      if (typeof doc.exitFullscreen === "function") {
        await doc.exitFullscreen();
      } else if (typeof doc.webkitExitFullscreen === "function") {
        await doc.webkitExitFullscreen();
      }
    } else if (video?.webkitDisplayingFullscreen) {
      if (typeof video.webkitExitFullscreen === "function") {
        video.webkitExitFullscreen();
      }
    } else if (typeof root.requestFullscreen === "function") {
      await root.requestFullscreen();
    } else if (typeof root.webkitRequestFullscreen === "function") {
      await root.webkitRequestFullscreen();
    } else if (canUseWebkitVideoFullscreen(video)) {
      video!.webkitEnterFullscreen!();
    }
  } catch {
    // Fullscreen can be blocked by policy; try native iOS video fullscreen fallback
    if (canUseWebkitVideoFullscreen(video) && !video?.webkitDisplayingFullscreen) {
      try {
        video!.webkitEnterFullscreen!();
      } catch {
        // Ignore gracefully
      }
    }
  }
}

async function togglePiP(): Promise<void> {
  const video = videoRef.value as
    | (HTMLVideoElement & {
        requestPictureInPicture?: () => Promise<PictureInPictureWindow>;
      })
    | null;
  if (!video || controlsDisabled.value || !supportsPiP.value) {
    return;
  }
  const doc = document as Document & {
    pictureInPictureElement?: Element | null;
    exitPictureInPicture?: () => Promise<void>;
  };
  try {
    if (doc.pictureInPictureElement === video) {
      await doc.exitPictureInPicture?.();
    } else if (typeof video.requestPictureInPicture === "function") {
      await video.requestPictureInPicture();
    }
  } catch {
    // PiP request may fail if metadata not ready or user gesture expired
  }
}

function reload(): void {
  clearAllTransientTimers();
  teardownColabOneVideoElement(videoRef.value);
  internalError.value = "";
  isBuffering.value = false;
  isPlaying.value = false;
  isScrubbing.value = false;
  isHoveringScrub.value = false;
  activeScrubPointerId = null;
  resumeAfterScrub = false;
  isDurationNonFinite.value = false;
  posterFrameTarget.value = null;
  hasAppliedPosterFrame = false;
  hasAttemptedAutoplayForSrc = false;
  bufferedSegments.value = [];
  reloadNonce.value += 1;
  void nextTick(() => {
    applyPrefsToVideo();
  });
}

function handleRetryClick(): void {
  internalError.value = "";
  emit("retry");
  if (hasSource.value) {
    reload();
  }
}

function handleLoadedMetadata(): void {
  const video = videoRef.value;
  if (!video) return;
  applyPrefsToVideo();

  const w = Number.isFinite(video.videoWidth) ? video.videoWidth : 0;
  const h = Number.isFinite(video.videoHeight) ? video.videoHeight : 0;
  const rawDur = video.duration;
  const hasFiniteDur = Number.isFinite(rawDur) && rawDur >= 0;
  isDurationNonFinite.value = !hasFiniteDur;
  const dur = hasFiniteDur ? rawDur : 0;

  videoWidth.value = w;
  videoHeight.value = h;
  duration.value = dur;
  if (!isScrubbing.value && Number.isFinite(video.currentTime)) {
    currentTime.value = video.currentTime;
  }
  syncBufferedRanges();

  emit("metadata", {
    width: w,
    height: h,
    duration: dur,
    aspect: classifyColabOneVideoAspect(w, h),
  });

  if (
    props.avoidBlackFirstFrame &&
    !props.autoplay &&
    !hasAppliedPosterFrame &&
    video.paused &&
    video.currentTime === 0
  ) {
    const previewAt = computeColabOnePosterFrameTime(dur);
    if (previewAt !== null) {
      hasAppliedPosterFrame = true;
      posterFrameTarget.value = previewAt;
      try {
        video.currentTime = previewAt;
      } catch {
        posterFrameTarget.value = null;
      }
    }
  }
}

function handleLoadedData(): void {
  clearBuffering();
  applyPrefsToVideo();
  syncBufferedRanges();
  const video = videoRef.value;
  if (
    props.autoplay &&
    !hasAttemptedAutoplayForSrc &&
    video &&
    video.paused &&
    !displayError.value
  ) {
    hasAttemptedAutoplayForSrc = true;
    void play();
  }
}

function handleCanPlay(): void {
  clearBuffering();
  syncBufferedRanges();
}

function handleDurationChange(): void {
  const video = videoRef.value;
  if (!video) return;
  if (Number.isFinite(video.duration) && video.duration >= 0) {
    isDurationNonFinite.value = false;
    duration.value = video.duration;
  } else {
    isDurationNonFinite.value = true;
    duration.value = 0;
  }
  syncBufferedRanges();
}

function handleTimeUpdate(): void {
  const video = videoRef.value;
  if (!video || isScrubbing.value) return;
  if (Number.isFinite(video.currentTime)) {
    const advanced = Math.abs(video.currentTime - currentTime.value) > 0.001;
    currentTime.value = video.currentTime;
    if (advanced && !video.paused) {
      clearBuffering();
    }
  }
}

function handleProgress(): void {
  syncBufferedRanges();
}

function handlePlay(): void {
  const video = videoRef.value;
  if (
    video &&
    posterFrameTarget.value !== null &&
    Math.abs(video.currentTime - posterFrameTarget.value) < 0.25
  ) {
    posterFrameTarget.value = null;
    try {
      video.currentTime = 0;
      currentTime.value = 0;
    } catch {
      // Non-fatal
    }
  }
  isPlaying.value = true;
  applyPrefsToVideo();
  emit("play");
}

function handlePlaying(): void {
  isPlaying.value = true;
  clearBuffering();
}

function handlePause(): void {
  isPlaying.value = false;
  clearBuffering();
  emit("pause");
}

function handleEnded(): void {
  isPlaying.value = false;
  clearBuffering();
  emit("ended");
}

function handleSeeked(): void {
  clearBuffering();
  const video = videoRef.value;
  if (video && !isScrubbing.value && Number.isFinite(video.currentTime)) {
    currentTime.value = video.currentTime;
  }
  syncBufferedRanges();
}

function handleWaiting(): void {
  scheduleBuffering();
}

function handleStalled(): void {
  scheduleBuffering();
}

function handleVideoError(): void {
  const video = videoRef.value;
  if (!hasSource.value || !video || !video.getAttribute("src")) {
    return;
  }
  clearBuffering();
  isPlaying.value = false;
  const message = describeColabOneMediaError(video.error);
  internalError.value = message;
  emit("error", message);
}

function handleEnterPiP(): void {
  isPiP.value = true;
}

function handleLeavePiP(): void {
  isPiP.value = false;
}

function handleVolumeChange(): void {
  const video = videoRef.value;
  if (!video) return;
  let changed = false;
  const patch: Partial<ColabOneVideoPrefs> = {};
  if (typeof video.muted === "boolean" && video.muted !== muted.value) {
    muted.value = video.muted;
    patch.muted = video.muted;
    changed = true;
  }
  if (
    Number.isFinite(video.volume) &&
    Math.abs(video.volume - volume.value) > 0.005
  ) {
    const clampedVol = Math.max(0, Math.min(1, video.volume));
    volume.value = clampedVol;
    if (clampedVol > 0) {
      lastNonZeroVolume = clampedVol;
    }
    patch.volume = clampedVol;
    changed = true;
  }
  if (changed) {
    saveColabOneVideoPrefs(patch);
  }
}

function handleWebkitBeginFullscreen(): void {
  isFullscreen.value = true;
}

function handleWebkitEndFullscreen(): void {
  isFullscreen.value = false;
}

function computeScrubPosition(clientX: number): {
  percent: number;
  time: number;
} {
  const el = scrubberRef.value;
  const dur = duration.value;
  if (!el || !Number.isFinite(dur) || dur <= 0) {
    return { percent: 0, time: 0 };
  }
  const rect = el.getBoundingClientRect();
  if (rect.width <= 0) {
    return { percent: 0, time: 0 };
  }
  const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
  return {
    percent: ratio * 100,
    time: ratio * dur,
  };
}

function commitThrottledScrub(targetTime: number): void {
  const now = performance.now();
  const elapsed = now - lastScrubCommitAt;
  if (elapsed >= 120) {
    clearScrubThrottle();
    lastScrubCommitAt = now;
    commitVideoTime(targetTime);
    return;
  }
  if (scrubThrottleTimer === null) {
    scrubThrottleTimer = window.setTimeout(() => {
      scrubThrottleTimer = null;
      if (isScrubbing.value) {
        lastScrubCommitAt = performance.now();
        commitVideoTime(scrubTime.value);
      }
    }, Math.max(16, 120 - elapsed));
  }
}

function handleScrubPointerDown(event: PointerEvent): void {
  if (event.pointerType === "mouse" && event.button !== 0) {
    return;
  }
  if (
    controlsDisabled.value ||
    isDurationNonFinite.value ||
    duration.value <= 0
  ) {
    return;
  }
  if (
    isScrubbing.value &&
    activeScrubPointerId !== null &&
    activeScrubPointerId !== event.pointerId
  ) {
    return;
  }
  event.preventDefault();
  posterFrameTarget.value = null;
  activeScrubPointerId = event.pointerId;
  const video = videoRef.value;
  resumeAfterScrub = Boolean(video && !video.paused && !video.ended);
  if (resumeAfterScrub) {
    pause();
  }
  isScrubbing.value = true;
  isHoveringScrub.value = true;
  try {
    scrubberRef.value?.setPointerCapture?.(event.pointerId);
  } catch {
    // Ignore pointer capture errors on synthetic events
  }
  const { percent, time } = computeScrubPosition(event.clientX);
  hoverPercent.value = percent;
  hoverTime.value = time;
  scrubTime.value = time;
  lastScrubCommitAt = performance.now();
  commitVideoTime(time);
}

function handleScrubPointerMove(event: PointerEvent): void {
  if (isDurationNonFinite.value || duration.value <= 0) return;
  if (isScrubbing.value) {
    if (
      activeScrubPointerId !== null &&
      event.pointerId !== activeScrubPointerId
    ) {
      return;
    }
    if (event.pointerType === "mouse" && (event.buttons & 1) === 0) {
      finishScrub(event, true);
      return;
    }
  }
  const { percent, time } = computeScrubPosition(event.clientX);
  hoverPercent.value = percent;
  hoverTime.value = time;
  isHoveringScrub.value = true;
  if (isScrubbing.value) {
    scrubTime.value = time;
    commitThrottledScrub(time);
  }
}

function finishScrub(event: PointerEvent, useEventPosition: boolean): void {
  if (!isScrubbing.value) return;
  if (
    activeScrubPointerId !== null &&
    event.pointerId !== activeScrubPointerId
  ) {
    return;
  }
  activeScrubPointerId = null;
  clearScrubThrottle();
  try {
    if (scrubberRef.value?.hasPointerCapture?.(event.pointerId)) {
      scrubberRef.value.releasePointerCapture(event.pointerId);
    }
  } catch {
    // Ignore release errors
  }
  const finalTime = useEventPosition
    ? computeScrubPosition(event.clientX).time
    : scrubTime.value;
  scrubTime.value = finalTime;
  isScrubbing.value = false;
  if (event.pointerType !== "mouse" || !useEventPosition) {
    isHoveringScrub.value = false;
  }
  commitVideoTime(finalTime);
  const shouldResume = resumeAfterScrub;
  resumeAfterScrub = false;
  if (
    shouldResume &&
    hasSource.value &&
    !displayError.value &&
    (duration.value <= 0 || finalTime < duration.value - 0.05)
  ) {
    void play();
  }
}

function handleScrubPointerUp(event: PointerEvent): void {
  finishScrub(event, true);
}

function handleScrubPointerCancel(event: PointerEvent): void {
  finishScrub(event, false);
}

function handleScrubPointerLeave(): void {
  if (!isScrubbing.value) {
    isHoveringScrub.value = false;
  }
}

function handleScrubberKeydown(event: KeyboardEvent): void {
  if (controlsDisabled.value || duration.value <= 0) return;
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    event.stopPropagation();
    seekBy(-5);
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    event.stopPropagation();
    seekBy(5);
  } else if (event.key === "Home") {
    event.preventDefault();
    event.stopPropagation();
    seekToStart();
  } else if (event.key === "End") {
    event.preventDefault();
    event.stopPropagation();
    commitVideoTime(duration.value);
  } else if (event.key === "PageUp") {
    event.preventDefault();
    event.stopPropagation();
    seekBy(15);
  } else if (event.key === "PageDown") {
    event.preventDefault();
    event.stopPropagation();
    seekBy(-15);
  }
}

function handleCanvasClick(event: MouseEvent): void {
  if (controlsDisabled.value) return;
  if (rateMenuOpen.value) {
    rateMenuOpen.value = false;
    return;
  }
  if (event.detail >= 2) {
    if (clickTimer !== null) {
      window.clearTimeout(clickTimer);
      clickTimer = null;
    }
    return;
  }
  if (clickTimer !== null) {
    window.clearTimeout(clickTimer);
  }
  clickTimer = window.setTimeout(() => {
    clickTimer = null;
    togglePlay();
  }, 180);
}

function handleCanvasDblClick(): void {
  if (clickTimer !== null) {
    window.clearTimeout(clickTimer);
    clickTimer = null;
  }
  if (controlsDisabled.value) return;
  void toggleFullscreen();
}

function handleFullscreenChange(): void {
  const root = rootRef.value;
  if (!root) {
    isFullscreen.value = isWebkitVideoFullscreen();
    return;
  }
  const active = getFullscreenElement();
  isFullscreen.value =
    Boolean(active && (active === root || root.contains(active))) ||
    isWebkitVideoFullscreen();
}

function handleDocumentPointerDown(event: PointerEvent): void {
  if (!rateMenuOpen.value) return;
  const target = event.target as Node | null;
  if (rateWrapRef.value && target && rateWrapRef.value.contains(target)) {
    return;
  }
  rateMenuOpen.value = false;
}

function isElementVisible(el: Element): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const style = window.getComputedStyle(el);
  if (
    style.display === "none" ||
    style.visibility === "hidden" ||
    style.opacity === "0"
  ) {
    return false;
  }
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function getNumericZIndex(el: Element): number {
  const parsed = Number.parseInt(window.getComputedStyle(el).zIndex || "0", 10);
  return Number.isFinite(parsed) ? parsed : 0;
}

function hasBlockingOverlayAbove(): boolean {
  if (typeof document === "undefined" || !rootRef.value) return false;
  if (isFullscreen.value) return false;

  const ownModalWrap = rootRef.value.closest(".ant-modal-wrap");
  const ownModalZ = ownModalWrap ? getNumericZIndex(ownModalWrap) : -1;

  const modalWraps = Array.from(document.querySelectorAll(".ant-modal-wrap"));
  const ownIndex = ownModalWrap ? modalWraps.indexOf(ownModalWrap) : -1;

  for (let i = 0; i < modalWraps.length; i += 1) {
    const wrap = modalWraps[i];
    if (wrap === ownModalWrap) continue;
    if (!isElementVisible(wrap)) continue;
    const z = getNumericZIndex(wrap);
    if (!ownModalWrap || z > ownModalZ || (z === ownModalZ && i > ownIndex)) {
      return true;
    }
  }

  const popups = document.querySelectorAll(
    ".ant-popover:not(.ant-popover-hidden), .ant-dropdown:not(.ant-dropdown-hidden), .ant-select-dropdown:not(.ant-select-dropdown-hidden)",
  );
  for (const popup of Array.from(popups)) {
    if (popup.contains(rootRef.value) || rootRef.value.contains(popup)) {
      continue;
    }
    if (isElementVisible(popup)) {
      return true;
    }
  }

  return false;
}

function handleGlobalKeydown(event: KeyboardEvent): void {
  if (!props.keyboardActive) return;
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (isColabOneEditableTarget(event.target)) return;
  if (!rootRef.value || !isElementVisible(rootRef.value)) return;
  if (hasBlockingOverlayAbove()) return;

  if (event.key === "Escape" && rateMenuOpen.value) {
    event.preventDefault();
    event.stopPropagation();
    rateMenuOpen.value = false;
    return;
  }

  if (controlsDisabled.value) return;

  if (event.code === "Space" || event.key === " ") {
    if (isColabOneVideoSpaceConflictTarget(event.target)) {
      return;
    }
    event.preventDefault();
    togglePlay();
    return;
  }

  const lowerKey = event.key.toLowerCase();

  if (lowerKey === "k") {
    event.preventDefault();
    togglePlay();
    return;
  }

  if (lowerKey === "j") {
    event.preventDefault();
    seekBy(-5);
    return;
  }

  if (lowerKey === "l") {
    event.preventDefault();
    seekBy(5);
    return;
  }

  if (
    props.arrowKeysSeek &&
    !event.shiftKey &&
    !isColabOneVideoArrowConflictTarget(event.target)
  ) {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      seekBy(-5);
      return;
    }
    if (event.key === "ArrowRight") {
      event.preventDefault();
      seekBy(5);
      return;
    }
  }

  if (
    event.key === "<" ||
    (event.shiftKey && (event.code === "Comma" || event.key === ","))
  ) {
    event.preventDefault();
    setRate(stepColabOneVideoRate(playbackRate.value, -1));
    return;
  }

  if (
    event.key === ">" ||
    (event.shiftKey && (event.code === "Period" || event.key === "."))
  ) {
    event.preventDefault();
    setRate(stepColabOneVideoRate(playbackRate.value, 1));
    return;
  }

  if (event.key === "," && !event.shiftKey) {
    event.preventDefault();
    stepFrame(-1);
    return;
  }

  if (event.key === "." && !event.shiftKey) {
    event.preventDefault();
    stepFrame(1);
    return;
  }

  if (lowerKey === "m") {
    event.preventDefault();
    toggleMute();
    return;
  }

  if (lowerKey === "f") {
    event.preventDefault();
    void toggleFullscreen();
    return;
  }

  if (event.key === "0" && !event.shiftKey) {
    event.preventDefault();
    seekToStart();
  }
}

watch(
  () => props.src,
  (nextSrc, prevSrc) => {
    if (prevSrc && prevSrc !== nextSrc) {
      teardownColabOneVideoElement(videoRef.value);
    }
    resetMediaState();
    if (!nextSrc) {
      teardownColabOneVideoElement(videoRef.value);
    } else {
      void nextTick(() => {
        applyPrefsToVideo();
      });
    }
  },
);

watch(
  () => props.error,
  (nextErr) => {
    if (!nextErr) {
      internalError.value = "";
    }
  },
);

function handleEscapeCapture(event: KeyboardEvent): void {
  if (!props.keyboardActive || !rateMenuOpen.value) return;
  if (event.key !== "Escape") return;
  if (!rootRef.value || !isElementVisible(rootRef.value)) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  event.stopPropagation();
  rateMenuOpen.value = false;
}

onMounted(() => {
  applyPrefsToVideo();
  window.addEventListener("keydown", handleEscapeCapture, true);
  window.addEventListener("keydown", handleGlobalKeydown);
  document.addEventListener("fullscreenchange", handleFullscreenChange);
  document.addEventListener("webkitfullscreenchange", handleFullscreenChange);
  document.addEventListener("pointerdown", handleDocumentPointerDown);
});

onBeforeUnmount(() => {
  clearAllTransientTimers();
  window.removeEventListener("keydown", handleEscapeCapture, true);
  window.removeEventListener("keydown", handleGlobalKeydown);
  document.removeEventListener("fullscreenchange", handleFullscreenChange);
  document.removeEventListener("webkitfullscreenchange", handleFullscreenChange);
  document.removeEventListener("pointerdown", handleDocumentPointerDown);
  if (typeof document !== "undefined") {
    const root = rootRef.value;
    const activeFs = getFullscreenElement();
    if (root && activeFs && (activeFs === root || root.contains(activeFs))) {
      const doc = document as Document & {
        webkitExitFullscreen?: () => Promise<void> | void;
      };
      if (typeof doc.exitFullscreen === "function") {
        void doc.exitFullscreen().catch(() => {});
      } else if (typeof doc.webkitExitFullscreen === "function") {
        try {
          void Promise.resolve(doc.webkitExitFullscreen()).catch(() => {});
        } catch {
          // Ignore webkit fullscreen exit errors
        }
      }
    }
    const video = videoRef.value as ColabOneWebkitVideoElement | null;
    if (video?.webkitDisplayingFullscreen && typeof video.webkitExitFullscreen === "function") {
      try {
        video.webkitExitFullscreen();
      } catch {
        // Ignore webkit video fullscreen exit errors
      }
    }
    if (video) {
      const doc = document as Document & {
        pictureInPictureElement?: Element | null;
        exitPictureInPicture?: () => Promise<void>;
      };
      if (doc.pictureInPictureElement === video) {
        void doc.exitPictureInPicture?.().catch(() => {});
      }
    }
  }
  teardownColabOneVideoElement(videoRef.value);
});

defineExpose({
  play,
  pause,
  togglePlay,
  seekBy,
  stepFrame,
  setRate,
  toggleMute,
  toggleFullscreen,
  reload,
  getVideoElement: () => videoRef.value,
});
</script>

<template>
  <div
    ref="rootRef"
    class="co-vp-root"
    :class="{
      'is-fullscreen': isFullscreen,
      'is-compact': compact,
      'is-playing': isPlaying,
    }"
    :data-testid="testIdPrefix"
  >
    <div
      class="co-vp-canvas"
      @click="handleCanvasClick"
      @dblclick="handleCanvasDblClick"
    >
      <video
        :key="reloadNonce"
        ref="videoRef"
        class="co-vp-video"
        :class="{ 'is-hidden': !hasSource || Boolean(displayError) }"
        :src="effectiveSrc"
        :autoplay="autoplay"
        playsinline
        preload="metadata"
        :controlslist="!allowDownload ? 'nodownload' : undefined"
        :data-testid="`${testIdPrefix}-video`"
        @contextmenu="!allowDownload ? $event.preventDefault() : undefined"
        @loadedmetadata="handleLoadedMetadata"
        @loadeddata="handleLoadedData"
        @canplay="handleCanPlay"
        @canplaythrough="handleCanPlay"
        @durationchange="handleDurationChange"
        @timeupdate="handleTimeUpdate"
        @progress="handleProgress"
        @play="handlePlay"
        @playing="handlePlaying"
        @pause="handlePause"
        @ended="handleEnded"
        @seeked="handleSeeked"
        @waiting="handleWaiting"
        @stalled="handleStalled"
        @error="handleVideoError"
        @volumechange="handleVolumeChange"
        @enterpictureinpicture="handleEnterPiP"
        @leavepictureinpicture="handleLeavePiP"
        @webkitbeginfullscreen="handleWebkitBeginFullscreen"
        @webkitendfullscreen="handleWebkitEndFullscreen"
      />

      <!-- Loading state -->
      <div
        v-if="loading"
        class="co-vp-overlay co-vp-overlay-backdrop"
        @click.stop
        @dblclick.stop
      >
        <div class="co-vp-state-card">
          <PhCircleNotch :size="26" class="co-vp-spin" />
          <span class="co-vp-state-text">{{ resolvedLoadingText }}</span>
        </div>
      </div>

      <!-- Error state -->
      <div
        v-else-if="displayError"
        class="co-vp-overlay co-vp-overlay-backdrop"
        @click.stop
        @dblclick.stop
      >
        <div class="co-vp-state-card co-vp-error-card">
          <PhWarningCircle :size="28" class="co-vp-error-icon" />
          <div class="co-vp-error-text">{{ displayError }}</div>
          <button
            type="button"
            class="co-vp-retry-btn"
            :data-testid="`${testIdPrefix}-retry-btn`"
            @click="handleRetryClick"
          >
            <PhArrowClockwise :size="15" />
            <span>{{ t("videoPlayer.retry") }}</span>
          </button>
        </div>
      </div>

      <!-- Empty state -->
      <div
        v-else-if="!hasSource"
        class="co-vp-overlay"
        @click.stop
        @dblclick.stop
      >
        <div class="co-vp-state-card co-vp-empty-card">
          <PhFilmSlate :size="28" class="co-vp-empty-icon" />
          <span class="co-vp-state-text">{{ resolvedEmptyText }}</span>
        </div>
      </div>

      <!-- Debounced buffering pill -->
      <div
        v-else-if="isBuffering"
        class="co-vp-buffering-pill"
        aria-live="polite"
      >
        <PhCircleNotch :size="16" class="co-vp-spin" />
        <span>{{ t("videoPlayer.buffering") }}</span>
      </div>

      <!-- Subtle center play trigger when paused & ready -->
      <button
        v-if="showCenterPlayBadge"
        type="button"
        class="co-vp-center-play"
        :aria-label="t('videoPlayer.playVideo')"
        @click.stop="togglePlay"
        @dblclick.stop="toggleFullscreen"
      >
        <PhPlay :size="26" weight="fill" class="co-vp-center-play-icon" />
      </button>

      <!-- Transient center HUD feedback pill -->
      <transition name="co-vp-hud-fade">
        <div v-if="hudMessage" class="co-vp-hud-pill" aria-live="polite">
          {{ hudMessage }}
        </div>
      </transition>
    </div>

    <!-- Non-occluding bottom toolbar -->
    <div class="co-vp-controls">
      <!-- Row 1: Precision interactive scrubber -->
      <div
        ref="scrubberRef"
        class="co-vp-scrub-wrap"
        :class="{
          'is-scrubbing': isScrubbing,
          'is-disabled': controlsDisabled || isDurationNonFinite || duration <= 0,
        }"
        :data-testid="`${testIdPrefix}-scrubber`"
        role="slider"
        tabindex="0"
        :aria-label="t('videoPlayer.progress')"
        :aria-valuemin="0"
        :aria-valuemax="ariaValuemax"
        :aria-valuenow="ariaValuenow"
        :aria-valuetext="`${formattedCurrentTime} / ${formattedDuration}`"
        @pointerdown="handleScrubPointerDown"
        @pointermove="handleScrubPointerMove"
        @pointerup="handleScrubPointerUp"
        @pointercancel="handleScrubPointerCancel"
        @lostpointercapture="handleScrubPointerCancel"
        @pointerleave="handleScrubPointerLeave"
        @keydown="handleScrubberKeydown"
      >
        <div
          v-if="isHoveringScrub && !isDurationNonFinite && duration > 0 && !controlsDisabled"
          class="co-vp-scrub-tooltip"
          :style="{
            left: `clamp(24px, ${hoverPercent}%, calc(100% - 24px))`,
          }"
        >
          {{ formattedHoverTime }}
        </div>

        <div class="co-vp-scrub-track">
          <div
            v-for="(seg, index) in bufferedSegments"
            :key="index"
            class="co-vp-scrub-buffered"
            :style="{
              left: `${seg.startPercent}%`,
              width: `${seg.widthPercent}%`,
            }"
          />
          <div
            class="co-vp-scrub-played"
            :style="{ width: `${progressPercent}%` }"
          />
          <div
            class="co-vp-scrub-thumb"
            :style="{ left: `${progressPercent}%` }"
          />
        </div>
      </div>

      <!-- Row 2: Transport & utility controls -->
      <div class="co-vp-row">
        <div class="co-vp-group co-vp-group-left">
          <button
            type="button"
            class="co-vp-btn co-vp-btn-primary"
            :disabled="controlsDisabled"
            :title="
              isPlaying
                ? `${t('videoPlayer.pause')} (Space / K)`
                : `${t('videoPlayer.play')} (Space / K)`
            "
            :aria-label="
              isPlaying ? t('videoPlayer.pause') : t('videoPlayer.play')
            "
            :data-testid="`${testIdPrefix}-play-toggle`"
            @click="togglePlay"
          >
            <PhPause v-if="isPlaying" :size="16" weight="fill" />
            <PhPlay v-else :size="16" weight="fill" />
          </button>

          <button
            type="button"
            class="co-vp-btn"
            :disabled="controlsDisabled"
            :title="`${t('videoPlayer.seekBack5s')} (J)`"
            :aria-label="t('videoPlayer.seekBack5s')"
            :data-testid="`${testIdPrefix}-seek-back`"
            @click="seekBy(-5)"
          >
            <PhRewind :size="15" />
          </button>

          <button
            type="button"
            class="co-vp-btn"
            :disabled="controlsDisabled"
            :title="`${t('videoPlayer.seekForward5s')} (L)`"
            :aria-label="t('videoPlayer.seekForward5s')"
            :data-testid="`${testIdPrefix}-seek-forward`"
            @click="seekBy(5)"
          >
            <PhFastForward :size="15" />
          </button>

          <button
            type="button"
            class="co-vp-btn co-vp-btn-frame"
            :disabled="controlsDisabled"
            :title="`${t('videoPlayer.prevFrame')} (,)`"
            :aria-label="t('videoPlayer.prevFrame')"
            :data-testid="`${testIdPrefix}-step-back`"
            @click="stepFrame(-1)"
          >
            <PhSkipBack :size="15" />
          </button>

          <button
            type="button"
            class="co-vp-btn co-vp-btn-frame"
            :disabled="controlsDisabled"
            :title="`${t('videoPlayer.nextFrame')} (.)`"
            :aria-label="t('videoPlayer.nextFrame')"
            :data-testid="`${testIdPrefix}-step-forward`"
            @click="stepFrame(1)"
          >
            <PhSkipForward :size="15" />
          </button>

          <div
            class="co-vp-time"
            :data-testid="`${testIdPrefix}-time`"
          >
            <span class="co-vp-time-cur">{{ formattedCurrentTime }}</span>
            <span class="co-vp-time-sep">/</span>
            <span class="co-vp-time-dur">{{ formattedDuration }}</span>
          </div>
        </div>

        <div class="co-vp-group co-vp-group-right">
          <span
            v-if="resolutionLabel"
            class="co-vp-res-badge"
            :title="t('videoPlayer.resolution')"
          >
            {{ resolutionLabel }}
          </span>

          <div ref="rateWrapRef" class="co-vp-rate-wrap">
            <button
              type="button"
              class="co-vp-btn co-vp-rate-btn"
              :class="{ 'is-active': rateMenuOpen || playbackRate !== 1 }"
              :disabled="controlsDisabled"
              :title="t('videoPlayer.playbackRateWithKeys')"
              :aria-label="t('videoPlayer.playbackRate')"
              :aria-expanded="rateMenuOpen"
              :data-testid="`${testIdPrefix}-rate-btn`"
              @click.stop="rateMenuOpen = !rateMenuOpen"
            >
              {{ formattedRate }}
            </button>

            <div
              v-if="rateMenuOpen"
              class="co-vp-rate-menu"
              role="menu"
              :aria-label="t('videoPlayer.chooseRate')"
              @click.stop
            >
              <button
                v-for="rateOption in COLABONE_VIDEO_RATES"
                :key="rateOption"
                type="button"
                role="menuitemradio"
                class="co-vp-rate-option"
                :class="{
                  'is-selected': Math.abs(playbackRate - rateOption) < 1e-6,
                }"
                :aria-checked="Math.abs(playbackRate - rateOption) < 1e-6"
                @click="setRate(rateOption)"
              >
                <span>{{ formatColabOneVideoRate(rateOption) }}</span>
                <span
                  v-if="Math.abs(playbackRate - rateOption) < 1e-6"
                  class="co-vp-rate-dot"
                />
              </button>
            </div>
          </div>

          <div class="co-vp-volume-wrap">
            <button
              type="button"
              class="co-vp-btn"
              :title="
                muted || volume <= 0
                  ? `${t('videoPlayer.unmute')} (M)`
                  : `${t('videoPlayer.mute')} (M)`
              "
              :aria-label="
                muted || volume <= 0
                  ? t('videoPlayer.unmute')
                  : t('videoPlayer.mute')
              "
              :data-testid="`${testIdPrefix}-mute-btn`"
              @click="toggleMute"
            >
              <PhSpeakerSimpleSlash
                v-if="muted || volume <= 0"
                :size="16"
              />
              <PhSpeakerSimpleLow v-else-if="volume < 0.5" :size="16" />
              <PhSpeakerSimpleHigh v-else :size="16" />
            </button>
            <input
              type="range"
              class="co-vp-volume-slider"
              min="0"
              max="1"
              step="0.05"
              :aria-label="t('videoPlayer.volume')"
              :value="effectiveVolume"
              :style="volumeSliderStyle"
              @input="handleVolumeInput"
            />
          </div>

          <button
            v-if="supportsPiP"
            type="button"
            class="co-vp-btn co-vp-btn-pip"
            :class="{ 'is-active': isPiP }"
            :disabled="controlsDisabled"
            :title="
              isPiP ? t('videoPlayer.exitPip') : t('videoPlayer.enterPip')
            "
            :aria-label="
              isPiP ? t('videoPlayer.exitPip') : t('videoPlayer.enterPip')
            "
            :data-testid="`${testIdPrefix}-pip-btn`"
            @click="togglePiP"
          >
            <PhPictureInPicture :size="16" />
          </button>

          <button
            type="button"
            class="co-vp-btn"
            :class="{ 'is-active': isFullscreen }"
            :title="
              isFullscreen
                ? `${t('videoPlayer.exitFullscreen')} (F)`
                : `${t('videoPlayer.enterFullscreen')} (F)`
            "
            :aria-label="
              isFullscreen
                ? t('videoPlayer.exitFullscreen')
                : t('videoPlayer.enterFullscreen')
            "
            :data-testid="`${testIdPrefix}-fullscreen-btn`"
            @click="toggleFullscreen"
          >
            <PhCornersIn v-if="isFullscreen" :size="16" />
            <PhCornersOut v-else :size="16" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.co-vp-root {
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: #07090e;
  border-radius: 12px;
  overflow: hidden;
  user-select: none;
  font-family: var(--co-font-sans);
  color: #e2e8f0;
}

.co-vp-root *,
.co-vp-root *::before,
.co-vp-root *::after {
  box-sizing: border-box;
}

.co-vp-root:fullscreen,
.co-vp-root.is-fullscreen {
  border-radius: 0;
  width: 100vw;
  height: 100vh;
  background: #000;
}

.co-vp-canvas {
  position: relative;
  flex: 1 1 0;
  min-height: 0;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #05070b;
  overflow: hidden;
  cursor: pointer;
  touch-action: manipulation;
}

.co-vp-video {
  display: block;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  background: #000;
}

.co-vp-video.is-hidden {
  opacity: 0;
  pointer-events: none;
}

/* Overlays */
.co-vp-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 6;
  cursor: default;
}

.co-vp-overlay-backdrop {
  background: rgba(5, 7, 11, 0.72);
  backdrop-filter: blur(4px);
}

.co-vp-state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  max-width: min(360px, 100%);
  text-align: center;
  color: #cbd5e1;
}

.co-vp-error-card {
  padding: 18px 22px;
  border-radius: 12px;
  background: rgba(15, 20, 30, 0.92);
  border: 1px solid rgba(239, 68, 68, 0.28);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
}

.co-vp-error-icon {
  color: #f87171;
}

.co-vp-error-text {
  font-size: 13px;
  line-height: 1.5;
  color: #f1f5f9;
  overflow-wrap: anywhere;
}

.co-vp-empty-icon {
  color: #64748b;
}

.co-vp-state-text {
  font-size: 13px;
  color: #94a3b8;
}

.co-vp-retry-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-top: 4px;
  padding: 6px 14px;
  border: 1px solid rgba(59, 130, 246, 0.45);
  border-radius: 8px;
  background: rgba(59, 130, 246, 0.16);
  color: #eff6ff;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    border-color 0.15s ease;
}

.co-vp-retry-btn:hover {
  background: rgba(59, 130, 246, 0.28);
  border-color: rgba(96, 165, 250, 0.72);
}

.co-vp-retry-btn:focus-visible {
  outline: 2px solid var(--co-accent, #3b82f6);
  outline-offset: 2px;
}

/* Buffering pill */
.co-vp-buffering-pill {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 5;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 14px;
  border-radius: 9999px;
  background: rgba(11, 14, 22, 0.82);
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #e2e8f0;
  font-size: 12.5px;
  font-weight: 500;
  pointer-events: none;
  backdrop-filter: blur(6px);
}

/* Center play badge */
.co-vp-center-play {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 4;
  width: 56px;
  height: 56px;
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 9999px;
  background: rgba(11, 15, 24, 0.68);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  backdrop-filter: blur(6px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.42);
  transition:
    transform 0.16s ease,
    background-color 0.16s ease,
    border-color 0.16s ease;
}

.co-vp-center-play:hover {
  transform: translate(-50%, -50%) scale(1.06);
  background: rgba(59, 130, 246, 0.88);
  border-color: rgba(147, 197, 253, 0.72);
}

.co-vp-center-play:focus-visible {
  outline: 2px solid var(--co-accent, #3b82f6);
  outline-offset: 3px;
}

.co-vp-center-play-icon {
  margin-left: 2px;
}

/* Center transient HUD toast */
.co-vp-hud-pill {
  position: absolute;
  top: 16px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 7;
  padding: 5px 12px;
  border-radius: 9999px;
  background: rgba(11, 15, 24, 0.84);
  border: 1px solid rgba(148, 163, 184, 0.2);
  color: #f8fafc;
  font-size: 12.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  pointer-events: none;
  backdrop-filter: blur(6px);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.36);
}

.co-vp-hud-fade-enter-active,
.co-vp-hud-fade-leave-active {
  transition: opacity 0.16s ease;
}

.co-vp-hud-fade-enter-from,
.co-vp-hud-fade-leave-to {
  opacity: 0;
}

/* Non-occluding bottom toolbar */
.co-vp-controls {
  position: relative;
  z-index: 12;
  flex: 0 0 auto;
  width: 100%;
  background: #0d111a;
  border-top: 1px solid rgba(148, 163, 184, 0.14);
  padding: 8px 12px 10px;
  color: #e2e8f0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-vp-root.is-compact .co-vp-controls {
  padding: 6px 10px 8px;
  gap: 4px;
}

/* Precision scrubber */
.co-vp-scrub-wrap {
  position: relative;
  width: 100%;
  height: 18px;
  display: flex;
  align-items: center;
  cursor: pointer;
  touch-action: none;
  outline: none;
}

.co-vp-scrub-wrap.is-disabled {
  cursor: default;
  opacity: 0.45;
}

.co-vp-scrub-tooltip {
  position: absolute;
  bottom: calc(100% + 6px);
  transform: translateX(-50%);
  padding: 2px 7px;
  border-radius: 6px;
  background: rgba(15, 23, 42, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.24);
  color: #f8fafc;
  font-family: var(--co-font-mono);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  line-height: 1.4;
  white-space: nowrap;
  pointer-events: none;
  z-index: 20;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.42);
}

.co-vp-scrub-track {
  position: relative;
  width: 100%;
  height: 4px;
  border-radius: 9999px;
  background: rgba(148, 163, 184, 0.22);
  transition: height 0.12s ease;
}

.co-vp-scrub-wrap:hover:not(.is-disabled) .co-vp-scrub-track,
.co-vp-scrub-wrap.is-scrubbing .co-vp-scrub-track,
.co-vp-scrub-wrap:focus-visible .co-vp-scrub-track {
  height: 6px;
}

.co-vp-scrub-wrap:focus-visible .co-vp-scrub-track {
  box-shadow: 0 0 0 2px var(--co-focus-ring, rgba(59, 130, 246, 0.45));
}

.co-vp-scrub-buffered {
  position: absolute;
  top: 0;
  bottom: 0;
  border-radius: 9999px;
  background: rgba(203, 213, 225, 0.34);
  pointer-events: none;
}

.co-vp-scrub-played {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  border-radius: 9999px;
  background: var(--co-accent, #3b82f6);
  pointer-events: none;
}

.co-vp-scrub-thumb {
  position: absolute;
  top: 50%;
  width: 12px;
  height: 12px;
  border-radius: 9999px;
  background: #ffffff;
  border: 2px solid var(--co-accent, #3b82f6);
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.48);
  transform: translate(-50%, -50%) scale(0.75);
  opacity: 0;
  pointer-events: none;
  transition:
    opacity 0.12s ease,
    transform 0.12s ease;
}

.co-vp-scrub-wrap:hover:not(.is-disabled) .co-vp-scrub-thumb,
.co-vp-scrub-wrap.is-scrubbing .co-vp-scrub-thumb,
.co-vp-scrub-wrap:focus-visible .co-vp-scrub-thumb {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
}

/* Controls row */
.co-vp-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.co-vp-group {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.co-vp-group-left {
  flex: 1 1 auto;
}

.co-vp-group-right {
  flex: 0 0 auto;
}

.co-vp-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  height: 28px;
  padding: 0 5px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: #cbd5e1;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    color 0.14s ease,
    border-color 0.14s ease;
}

.co-vp-root.is-compact .co-vp-btn {
  min-width: 26px;
  height: 26px;
  padding: 0 4px;
}

.co-vp-btn:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.1);
  color: #ffffff;
}

.co-vp-btn:focus-visible {
  outline: 2px solid var(--co-accent, #3b82f6);
  outline-offset: 1px;
}

.co-vp-btn:disabled {
  opacity: 0.36;
  cursor: not-allowed;
}

.co-vp-btn.is-active {
  color: #93c5fd;
  background: rgba(59, 130, 246, 0.18);
  border-color: rgba(59, 130, 246, 0.32);
}

.co-vp-btn-primary {
  color: #f8fafc;
  background: rgba(255, 255, 255, 0.08);
}

.co-vp-btn-primary:hover:not(:disabled) {
  background: rgba(59, 130, 246, 0.85);
  color: #ffffff;
}

.co-vp-time {
  margin-left: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-family: var(--co-font-mono);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  color: #94a3b8;
}

.co-vp-time-cur {
  color: #f1f5f9;
  font-weight: 500;
}

.co-vp-time-sep {
  opacity: 0.55;
}

.co-vp-res-badge {
  padding: 2px 7px;
  border-radius: 6px;
  background: rgba(148, 163, 184, 0.12);
  border: 1px solid rgba(148, 163, 184, 0.16);
  color: #94a3b8;
  font-family: var(--co-font-mono);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  line-height: 1.4;
  white-space: nowrap;
}

.co-vp-root.is-compact .co-vp-res-badge {
  display: none;
}

/* Rate selector popover */
.co-vp-rate-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.co-vp-rate-btn {
  min-width: 40px;
  padding: 0 7px;
  font-family: var(--co-font-mono);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
}

.co-vp-rate-menu {
  position: absolute;
  bottom: calc(100% + 8px);
  right: 0;
  z-index: 30;
  min-width: 84px;
  max-height: min(220px, 55dvh);
  overflow-y: auto;
  padding: 4px;
  border-radius: 10px;
  background: #131926;
  border: 1px solid rgba(148, 163, 184, 0.22);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.52);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.co-vp-rate-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 4px 8px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: #cbd5e1;
  font-family: var(--co-font-mono);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  text-align: left;
  transition:
    background-color 0.12s ease,
    color 0.12s ease;
}

.co-vp-rate-option:hover {
  background: rgba(255, 255, 255, 0.1);
  color: #ffffff;
}

.co-vp-rate-option.is-selected {
  background: rgba(59, 130, 246, 0.22);
  color: #93c5fd;
  font-weight: 600;
}

.co-vp-rate-dot {
  width: 5px;
  height: 5px;
  border-radius: 9999px;
  background: var(--co-accent, #3b82f6);
}

/* Volume slider */
.co-vp-volume-wrap {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.co-vp-volume-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 64px;
  height: 4px;
  border-radius: 9999px;
  background: linear-gradient(
    to right,
    var(--co-accent, #3b82f6) 0%,
    var(--co-accent, #3b82f6) var(--co-vp-vol-pct, 100%),
    rgba(148, 163, 184, 0.28) var(--co-vp-vol-pct, 100%),
    rgba(148, 163, 184, 0.28) 100%
  );
  cursor: pointer;
  outline: none;
}

.co-vp-root.is-compact .co-vp-volume-slider {
  width: 48px;
}

.co-vp-volume-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 11px;
  height: 11px;
  border-radius: 9999px;
  background: #ffffff;
  border: 2px solid var(--co-accent, #3b82f6);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.45);
  cursor: pointer;
}

.co-vp-volume-slider::-moz-range-thumb {
  width: 11px;
  height: 11px;
  border-radius: 9999px;
  background: #ffffff;
  border: 2px solid var(--co-accent, #3b82f6);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.45);
  cursor: pointer;
}

.co-vp-volume-slider:focus-visible {
  box-shadow: 0 0 0 2px var(--co-focus-ring, rgba(59, 130, 246, 0.45));
}

/* Spinner */
@keyframes co-vp-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.co-vp-spin {
  animation: co-vp-spin 1s linear infinite;
}

:root[data-motion="reduce"] .co-vp-spin {
  animation-duration: 3s;
}

/* Narrow viewport responsiveness */
@media (max-width: 640px) {
  .co-vp-res-badge {
    display: none;
  }
}

@media (max-width: 520px) {
  .co-vp-controls {
    padding: 6px 10px 8px;
    gap: 5px;
  }

  .co-vp-row {
    gap: 6px;
  }

  .co-vp-group {
    gap: 2px;
  }

  .co-vp-btn {
    min-width: 26px;
    height: 28px;
    padding: 0 4px;
  }

  .co-vp-rate-btn {
    min-width: 34px;
    padding: 0 5px;
    font-size: 11px;
  }

  .co-vp-time {
    margin-left: 4px;
    gap: 3px;
    font-size: 11px;
  }

  .co-vp-btn-frame,
  .co-vp-btn-pip,
  .co-vp-volume-slider {
    display: none;
  }
}

@media (max-width: 340px) {
  .co-vp-row {
    flex-wrap: wrap;
    row-gap: 4px;
  }
}

/* Compact touch landscape phones / very short viewports: maximize video space and keep rate menu horizontal */
@media (pointer: coarse) and (max-height: 540px), (max-height: 460px) {
  .co-vp-controls {
    padding: 4px 10px 6px;
    gap: 3px;
  }

  .co-vp-scrub-wrap {
    height: 14px;
  }

  .co-vp-btn {
    min-width: 26px;
    height: 26px;
  }

  .co-vp-center-play {
    width: 44px;
    height: 44px;
  }

  .co-vp-rate-menu {
    flex-direction: row;
    flex-wrap: nowrap;
    min-width: 0;
    width: max-content;
    max-width: calc(100vw - 24px);
    max-height: none;
    overflow-x: auto;
    overflow-y: hidden;
    bottom: calc(100% + 6px);
    gap: 2px;
    padding: 3px;
  }

  .co-vp-rate-option {
    width: auto;
    padding: 4px 7px;
    white-space: nowrap;
  }

  .co-vp-rate-dot {
    display: none;
  }
}

.co-vp-root.is-compact .co-vp-btn-frame,
.co-vp-root.is-compact .co-vp-btn-pip,
.co-vp-root.is-compact .co-vp-volume-slider {
  display: none;
}
</style>
