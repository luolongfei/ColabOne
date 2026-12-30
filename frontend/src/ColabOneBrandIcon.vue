<script setup lang="ts">
import { computed, useId } from "vue";
import {
  COLABONE_BRAND_ICONS,
  scopeColabOneBrandSvgIds,
  type ColabOneBrandIconName,
} from "./colabOneBrandIcons";

defineOptions({
  name: "ColabOneBrandIcon",
});

const props = withDefaults(
  defineProps<{
    name: ColabOneBrandIconName;
    size?: number | string;
    badge?: "none" | "circle" | "rounded";
    title?: string;
  }>(),
  {
    size: 16,
    badge: "none",
    title: "",
  },
);

const instanceId = useId();

const iconDef = computed(() => COLABONE_BRAND_ICONS[props.name]);

const pxSize = computed(() => {
  const num = Number(props.size);
  return Number.isFinite(num) && num > 0 ? num : 16;
});

const innerSize = computed(() =>
  props.badge === "none" ? pxSize.value : Math.max(10, Math.round(pxSize.value * 0.78)),
);

const scopedBody = computed(() => {
  const def = iconDef.value;
  if (!def) return "";
  return def.hasIds ? scopeColabOneBrandSvgIds(def.body, instanceId) : def.body;
});
</script>

<template>
  <span
    v-if="badge !== 'none'"
    class="co-brand-mark-badge"
    :class="`is-${badge}`"
    :style="{ width: `${pxSize}px`, height: `${pxSize}px` }"
    :aria-hidden="title ? undefined : 'true'"
    :aria-label="title || undefined"
    :role="title ? 'img' : undefined"
    :title="title || undefined"
    :data-brand-icon="name"
  >
    <svg
      v-if="iconDef"
      class="co-brand-mark is-in-badge"
      :width="innerSize"
      :height="innerSize"
      :viewBox="iconDef.viewBox"
      :fill="iconDef.fill || 'none'"
      :fill-rule="iconDef.fillRule as 'nonzero' | 'evenodd' | undefined"
      aria-hidden="true"
      focusable="false"
      :data-brand-icon="name"
      v-html="scopedBody"
    />
  </span>
  <svg
    v-else-if="iconDef"
    class="co-brand-mark"
    :width="pxSize"
    :height="pxSize"
    :viewBox="iconDef.viewBox"
    :fill="iconDef.fill || 'none'"
    :fill-rule="iconDef.fillRule as 'nonzero' | 'evenodd' | undefined"
    :aria-hidden="title ? undefined : 'true'"
    :aria-label="title || undefined"
    :role="title ? 'img' : undefined"
    focusable="false"
    :data-brand-icon="name"
    v-html="scopedBody"
  />
</template>

<style scoped>
:where(.co-brand-mark) {
  display: inline-block;
  flex-shrink: 0;
  vertical-align: middle;
}

:where(.co-brand-mark-badge) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: #ffffff;
  color: #111827;
  box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.08);
  line-height: 0;
}

:where(.co-brand-mark-badge.is-circle) {
  border-radius: 999px;
}

:where(.co-brand-mark-badge.is-rounded) {
  border-radius: 4px;
}

:root[data-theme="dark"] .co-brand-mark[data-brand-icon="qwen"]:not(.is-in-badge) {
  filter: brightness(1.48) saturate(1.1);
}
</style>
