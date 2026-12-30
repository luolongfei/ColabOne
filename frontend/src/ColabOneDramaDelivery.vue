<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Select as ASelect } from "ant-design-vue";
import { PhEye, PhEyeSlash } from "@phosphor-icons/vue";
import { colabOneCommand } from "./api";
import type {
  ColabOneDramaDelivery,
  ColabOneDramaPlan,
} from "./colabOneShortDrama";

const props = defineProps<{
  delivery: ColabOneDramaDelivery;
  plan: ColabOneDramaPlan;
  supported: boolean;
  officialAllowed: boolean;
  share: boolean;
  complete: boolean;
  disabled: boolean;
}>();
const emit = defineEmits<{
  change: [delivery: ColabOneDramaDelivery];
  submit: [delivery: ColabOneDramaDelivery];
  upgrade: [];
}>();
const options = computed(() => [
  { value: "final", label: "768P · H3 原画" },
  { value: "sr1080", label: "1080P · Colab 超分" },
  ...(props.officialAllowed
    ? [{ value: "h3_1080", label: "1080P · MiniMax 再生成（付费）" }]
    : []),
]);
const choice = computed({
  get: () => props.delivery,
  set: (value) => emit("change", value),
});
const missing = computed(
  () => props.delivery !== "final" && !props.supported && !props.complete,
);
const paid = computed(
  () => props.delivery === "h3_1080" && props.officialAllowed && !missing.value,
);
const size = computed(() =>
  props.plan.format === "9:16" ? "1080 × 1920" : "1920 × 1080",
);
const scenes = computed(() =>
  props.plan.shots.filter((s) => s.kind !== "card"),
);
const seconds = computed(() =>
  props.plan.shots.reduce((n, s) => n + s.seconds, 0),
);
const confirmation = ref<HTMLDialogElement>();
const secret = ref<HTMLInputElement>();
type Region = "cn" | "global";
const region = ref<Region>("cn");
const configured = ref<boolean>();
const saving = ref(false);
const showSecret = ref(false);
const error = ref("");
let configGen = 0;
let backdropPressed = false;
const ready = computed(
  () =>
    !props.disabled &&
    !props.complete &&
    !missing.value &&
    (props.delivery !== "h3_1080" ||
      (paid.value &&
        !saving.value &&
        configured.value === true &&
        scenes.value.length > 0)),
);

async function configure(action: "status" | "save" | "remove") {
  if (!paid.value || saving.value || (props.disabled && action !== "status"))
    return;
  error.value = "";
  const key = action === "save" ? secret.value?.value.trim() || "" : "";
  if (action === "save" && !/^[!-~]{1,512}$/.test(key)) {
    error.value = "请输入有效的 API Key，密钥中不能有空格。";
    return;
  }
  const gen = ++configGen;
  saving.value = true;
  if (secret.value) secret.value.value = "";
  showSecret.value = false;
  try {
    const status = await colabOneCommand<{
      configured: boolean;
      region: Region;
    }>(
      action === "status"
        ? "short_drama.h3_status"
        : "short_drama.h3_configure",
      action === "status" ? {} : { region: region.value, api_key: key },
    );
    if (gen !== configGen || !paid.value) return;
    if (
      typeof status?.configured !== "boolean" ||
      !["cn", "global"].includes(status.region)
    )
      throw new Error();
    region.value = status.region;
    configured.value = status.configured;
  } catch {
    if (gen !== configGen || !paid.value) return;
    // Never echo a bridge error containing the request or its credentials.
    configured.value = undefined;
    error.value = "无法确认本机密钥状态，请检查桌面端版本和密钥后重试。";
  } finally {
    if (gen === configGen) saving.value = false;
  }
}
function onSecretEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  event.stopPropagation();
  event.preventDefault();
  void configure("save");
}
function onDialogPointerdown(event: PointerEvent) {
  backdropPressed = event.target === event.currentTarget;
}
function onDialogClick(event: MouseEvent) {
  const shouldClose = backdropPressed && event.target === event.currentTarget;
  backdropPressed = false;
  if (shouldClose) confirmation.value?.close();
}
watch(
  paid,
  (active) => {
    confirmation.value?.close();
    showSecret.value = false;
    error.value = "";
    if (active) {
      void configure("status");
    } else {
      configGen += 1;
      saving.value = false;
    }
  },
  { immediate: true },
);
function request() {
  if (!ready.value) return;
  if (paid.value) confirmation.value?.showModal();
  else emit("submit", props.delivery);
}
function confirmPaid() {
  if (!confirmation.value?.open) return;
  confirmation.value.close();
  if (ready.value && paid.value) emit("submit", "h3_1080");
}
defineExpose({ ready, request });
</script>

<template>
  <div class="co-drama-delivery co-stack">
    <div class="co-row">
      <div class="co-row co-gap">
        <strong>成品规格</strong>
        <ASelect
          class="co-delivery-choice"
          v-model:value="choice"
          aria-label="成品规格"
          :options="options"
          :disabled="saving || disabled"
        />
      </div>
      <span v-if="missing" role="status" class="co-row co-gap">
        <span class="co-hint">{{
          share
            ? "请联系机主升级远端服务以支持 1080P。"
            : "当前远端服务需热更新后才能制作 1080P。"
        }}</span>
        <button v-if="!share" class="co-btn co-small" @click="emit('upgrade')">
          热更新
        </button>
      </span>
      <span v-else-if="delivery === 'sr1080'" class="co-hint">
        {{ size }} · 由 Colab 对 768P 原画逐帧 AI 超分，消耗 GPU 算力，无额外
        API 费用。
      </span>
      <span v-else-if="paid" class="co-hint">
        {{ size }} · MiniMax 以 768P 原画再生成 2K 视频并缩至
        1080P，动作细节可能改变。
      </span>
      <span v-else class="co-hint">由 Colab 直接生成，适合先看正式画面。</span>
    </div>
    <template v-if="paid">
      <div v-if="!scenes.length" class="co-hint">
        全片只有字卡，请使用 Colab 超分直接制作 1080P。
      </div>
      <div v-else-if="configured" class="co-row co-gap">
        <span class="co-hint"
          >本机已配置 MiniMax
          {{ region === "cn" ? "国内站" : "国际站" }}密钥。</span
        >
        <button
          class="co-btn co-small"
          :disabled="saving || disabled"
          @click="configure('remove')"
        >
          移除本机密钥
        </button>
      </div>
      <div v-else-if="configured === false" class="co-stack">
        <div class="co-row co-gap">
          <ASelect
            class="co-delivery-region"
            v-model:value="region"
            aria-label="MiniMax 站点"
            :options="[
              { value: 'cn', label: '国内站' },
              { value: 'global', label: '国际站' },
            ]"
            :disabled="saving || disabled"
          />
          <div class="co-delivery-secret-wrap">
            <input
              ref="secret"
              :type="showSecret ? 'text' : 'password'"
              autocomplete="new-password"
              aria-label="MiniMax API Key"
              placeholder="MiniMax API Key"
              spellcheck="false"
              :disabled="saving || disabled"
              @keydown.enter="onSecretEnter"
            />
            <button
              type="button"
              class="co-btn co-tool co-secret-toggle"
              :aria-label="showSecret ? '隐藏密钥' : '显示密钥'"
              :title="showSecret ? '隐藏密钥' : '显示密钥'"
              @click="showSecret = !showSecret"
            >
              <PhEye v-if="showSecret" :size="15" />
              <PhEyeSlash v-else :size="15" />
            </button>
          </div>
          <button
            class="co-btn co-small"
            :disabled="saving || disabled"
            @click="configure('save')"
          >
            保存到本机
          </button>
        </div>
        <span class="co-hint"
          >密钥由桌面端保管，不写入工程。保存密钥不会开始拍摄。</span
        >
      </div>
      <span v-else-if="saving" role="status" class="co-hint"
        >正在读取本机密钥状态…</span
      >
      <div v-if="error" role="alert" class="co-row co-gap">
        {{ error }}
        <button
          v-if="configured === undefined"
          class="co-btn co-small"
          @click="configure('status')"
        >
          重试
        </button>
      </div>
      <dialog
        ref="confirmation"
        class="co-drama-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="co-confirm-h3"
        @cancel.stop
        @pointerdown="onDialogPointerdown"
        @click="onDialogClick"
      >
        <div class="co-stack">
          <h3 id="co-confirm-h3">确认本次使用 MiniMax 付费再生成？</h3>
          <strong
            >《{{ plan.title.trim() || "未命名短剧" }}》 · {{ seconds }} 秒 ·
            {{ size }}</strong
          >
          <p>
            共 {{ scenes.length }} 个视频镜头。当前 Colab
            将使用本机配置的密钥，把需要再生成的每镜 768P
            视频、提示词和参考素材发送给 MiniMax
            {{ region === "cn" ? "国内站" : "国际站" }}。
          </p>
          <p>
            输入视频按每秒 24 帧拍摄，至少 107
            帧。短镜头先拍足时长，再按原分镜剪回。
          </p>
          <p>MiniMax 可能按实际请求收费，已送出的云端镜头取消后仍可能计费。</p>
          <div class="co-row co-end">
            <button class="co-btn" autofocus @click="confirmation?.close()">
              取消
            </button>
            <button
              class="co-btn co-primary"
              :disabled="!ready"
              @click="confirmPaid"
            >
              确认本次付费生成
            </button>
          </div>
        </div>
      </dialog>
    </template>
  </div>
</template>

<style>
#co-short-drama .co-app .co-drama-delivery {
  margin-top: 16px;
  padding: 16px 18px;
  background: var(--co-surface);
  border: 1px solid var(--co-border-secondary);
  border-radius: var(--co-radius-lg, 16px);
  box-shadow: var(--co-card-shadow);
  gap: 10px;
  & .co-delivery-choice {
    width: min(255px, 100%);
  }
  & .co-delivery-region {
    width: 112px;
    flex: none;
  }
  & > .co-row > .co-hint {
    flex: 1 1 200px;
  }
  & .co-delivery-secret-wrap {
    position: relative;
    display: flex;
    align-items: center;
    flex: 1 1 200px;
    max-width: 360px;
    & input {
      width: 100%;
      padding-right: 36px;
    }
    & .co-secret-toggle {
      position: absolute;
      right: 4px;
      width: 28px;
      min-height: 28px;
      padding: 0;
    }
  }
  & [role="alert"] {
    padding: 8px 12px;
    border-radius: var(--co-radius-sm, 8px);
    background: var(--co-danger-bg);
    border: 1px solid var(--co-danger-border);
    color: var(--co-danger-text);
    font-size: 13px;
  }
}
</style>
