<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { DatePicker as ADatePicker } from "ant-design-vue";
import type { Dayjs } from "dayjs";
import { PhCalendarBlank } from "@phosphor-icons/vue";
import {
  isColabOneCoarsePointer,
  isColabOneDateDisabled,
  isValidColabOneDateString,
} from "./colabOneDatePicker";

const props = withDefaults(
  defineProps<{
    id?: string;
    value?: string;
    disabled?: boolean;
    allowClear?: boolean;
    disableFuture?: boolean;
    minDate?: string;
    maxDate?: string;
    placeholder?: string;
    size?: "small" | "middle" | "large";
    format?: string;
    valueFormat?: string;
    inputReadOnly?: boolean;
    placement?: "bottomLeft" | "bottomRight" | "topLeft" | "topRight";
    popupClassName?: string;
  }>(),
  {
    id: undefined,
    value: "",
    disabled: false,
    allowClear: false,
    disableFuture: false,
    minDate: "",
    maxDate: "",
    placeholder: undefined,
    size: "middle",
    format: "YYYY-MM-DD",
    valueFormat: "YYYY-MM-DD",
    inputReadOnly: undefined,
    placement: "bottomLeft",
    popupClassName: "",
  },
);

const emit = defineEmits<{
  "update:value": [value: string];
  change: [value: string];
  openChange: [open: boolean];
}>();

const coarsePointer = ref<boolean>(isColabOneCoarsePointer());
const pickerOpen = ref<boolean>(false);
let pointerMql: MediaQueryList | null = null;
let suppressEscapeEvent: KeyboardEvent | null = null;

function onPointerMediaChange(e: MediaQueryListEvent) {
  coarsePointer.value = e.matches;
}

onMounted(() => {
  if (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function"
  ) {
    try {
      pointerMql = window.matchMedia("(pointer: coarse)");
      coarsePointer.value = pointerMql.matches;
      if (typeof pointerMql.addEventListener === "function") {
        pointerMql.addEventListener("change", onPointerMediaChange);
      } else if (typeof pointerMql.addListener === "function") {
        pointerMql.addListener(onPointerMediaChange);
      }
    } catch {
      pointerMql = null;
    }
  }
});

onBeforeUnmount(() => {
  if (pointerMql) {
    if (typeof pointerMql.removeEventListener === "function") {
      pointerMql.removeEventListener("change", onPointerMediaChange);
    } else if (typeof pointerMql.removeListener === "function") {
      pointerMql.removeListener(onPointerMediaChange);
    }
  }
  pointerMql = null;
  suppressEscapeEvent = null;
});

const effectiveInputReadOnly = computed<boolean>(() =>
  props.inputReadOnly !== undefined ? props.inputReadOnly : coarsePointer.value,
);

const boundValue = computed<string | undefined>(() => {
  const trimmed = typeof props.value === "string" ? props.value.trim() : "";
  if (!trimmed) return undefined;
  return isValidColabOneDateString(trimmed, props.valueFormat)
    ? trimmed
    : undefined;
});

const mergedPopupClassName = computed<string>(() =>
  props.popupClassName
    ? `co-date-picker-dropdown ${props.popupClassName}`
    : "co-date-picker-dropdown",
);

function handleDisabledDate(current: Dayjs): boolean {
  if (!current || typeof current.format !== "function") return false;
  return isColabOneDateDisabled(current.format("YYYY-MM-DD"), {
    disableFuture: props.disableFuture,
    minDate: props.minDate,
    maxDate: props.maxDate,
  });
}

function handleOpenChange(open: boolean) {
  pickerOpen.value = open;
  emit("openChange", open);
}

// Ant Design Vue vc-picker closes its popup on Escape without stopping event
// propagation, which would also dismiss an enclosing AModal. Capture whether the
// popup was open before vc-picker handles Escape, then stop propagation on bubble
// so Escape closes only the calendar popup while leaving the parent modal open.
function handleHostKeydownCapture(e: KeyboardEvent) {
  if (e.key === "Escape" && pickerOpen.value) {
    suppressEscapeEvent = e;
  } else {
    suppressEscapeEvent = null;
  }
}

function handleHostKeydownBubble(e: KeyboardEvent) {
  if (suppressEscapeEvent === e) {
    suppressEscapeEvent = null;
    e.stopPropagation();
  }
}

function handleUpdateValue(val: Dayjs | string | null) {
  const next =
    typeof val === "string"
      ? val
      : val && typeof val.format === "function"
        ? val.format(props.valueFormat)
        : "";
  emit("update:value", next);
}

function handleChange(val: Dayjs | string | null, dateString: string) {
  const next =
    typeof val === "string"
      ? val
      : val && typeof val.format === "function"
        ? val.format(props.valueFormat)
        : typeof dateString === "string"
          ? dateString
          : "";
  emit("change", next);
}
</script>

<template>
  <div
    class="co-date-picker-host"
    @keydown.capture="handleHostKeydownCapture"
    @keydown="handleHostKeydownBubble"
  >
    <ADatePicker
      :id="id"
      :value="boundValue"
      :value-format="valueFormat"
      :format="format"
      :disabled="disabled"
      :allow-clear="allowClear"
      :placeholder="placeholder"
      :size="size"
      :input-read-only="effectiveInputReadOnly"
      :placement="placement"
      :disabled-date="handleDisabledDate"
      :popup-class-name="mergedPopupClassName"
      class="co-date-picker"
      @open-change="handleOpenChange"
      @update:value="handleUpdateValue"
      @change="handleChange"
    >
      <template #suffixIcon>
        <PhCalendarBlank
          :size="14"
          weight="duotone"
          class="co-date-picker-icon"
          aria-hidden="true"
        />
      </template>
    </ADatePicker>
  </div>
</template>

<style scoped>
.co-date-picker-host,
.co-date-picker {
  width: 100%;
}

.co-date-picker :deep(.ant-picker-input > input) {
  font-family: var(--co-font-mono);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.co-date-picker-icon {
  color: var(--co-muted);
  display: inline-flex;
  align-items: center;
}
</style>

<style>
.co-date-picker-dropdown .ant-picker-panel-container {
  border: 1px solid var(--co-border-secondary);
  box-shadow: var(--co-toast-shadow);
}

.co-date-picker-dropdown .ant-picker-cell-inner,
.co-date-picker-dropdown .ant-picker-header-view {
  font-variant-numeric: tabular-nums;
}
</style>
