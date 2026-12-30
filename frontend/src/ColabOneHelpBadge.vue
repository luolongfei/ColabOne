<script setup lang="ts">
import { computed, ref } from "vue";
import { Popover as APopover } from "ant-design-vue";
import type { TooltipPlacement } from "ant-design-vue/es/tooltip";
import { PhQuestion } from "@phosphor-icons/vue";
import { colabOneLocaleCode, t } from "./i18n";

export interface ColabOneHelpBadgeItem {
  label: string;
  desc: string;
}

defineOptions({
  name: "ColabOneHelpBadge",
});

const props = withDefaults(
  defineProps<{
    title?: string;
    content?: string;
    items?: ColabOneHelpBadgeItem[];
    tip?: string;
    placement?: TooltipPlacement;
    ariaLabel?: string;
    size?: number;
  }>(),
  {
    title: "",
    content: "",
    items: () => [],
    tip: "",
    placement: "top",
    ariaLabel: "",
    size: 13,
  },
);

const open = ref(false);

const resolvedAria = computed(
  () =>
    props.ariaLabel ||
    (props.title ? t("common.helpAbout", { title: props.title }) : t("common.helpInfo")),
);

const itemSeparator = computed(() =>
  colabOneLocaleCode.value === "en-US" || colabOneLocaleCode.value === "ko-KR"
    ? ": "
    : "：",
);
</script>

<template>
  <APopover
    v-model:open="open"
    :trigger="['hover', 'click']"
    :placement="placement"
    :mouse-enter-delay="0.12"
    :mouse-leave-delay="0.12"
    :destroy-tooltip-on-hide="true"
    overlay-class-name="co-help-badge-popover"
    :overlay-style="{ maxWidth: 'min(340px, 88vw)' }"
  >
    <template #content>
      <div class="co-help-badge-card" @click.stop>
        <div v-if="title" class="co-help-badge-title">{{ title }}</div>
        <p v-if="content" class="co-help-badge-desc">{{ content }}</p>
        <ul v-if="items && items.length > 0" class="co-help-badge-list">
          <li v-for="(item, idx) in items" :key="idx" class="co-help-badge-item">
            <strong>{{ item.label }}{{ itemSeparator }}</strong>
            <span>{{ item.desc }}</span>
          </li>
        </ul>
        <div v-if="tip" class="co-help-badge-tip">{{ tip }}</div>
      </div>
    </template>
    <button
      type="button"
      class="co-help-badge-btn"
      :aria-label="resolvedAria"
      :aria-expanded="open"
      aria-haspopup="dialog"
      @click.prevent.stop
    >
      <PhQuestion :size="size" weight="bold" aria-hidden="true" />
    </button>
  </APopover>
</template>

<style scoped>
.co-help-badge-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 17px;
  height: 17px;
  padding: 0;
  margin-left: 3px;
  border: 1px solid var(--co-border);
  border-radius: 999px;
  background: var(--co-surface);
  color: var(--co-muted);
  cursor: help;
  vertical-align: -2px;
  flex-shrink: 0;
  transition:
    border-color 0.16s ease,
    color 0.16s ease,
    background-color 0.16s ease;
}

@media (pointer: coarse) {
  .co-help-badge-btn::before {
    content: "";
    position: absolute;
    inset: -8px;
  }
}

.co-help-badge-btn:hover,
.co-help-badge-btn:focus-visible {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  outline: none;
}

.co-help-badge-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--co-text);
}

.co-help-badge-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--co-text);
}

.co-help-badge-desc {
  margin: 0;
  color: var(--co-secondary-text);
}

.co-help-badge-list {
  margin: 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: var(--co-secondary-text);
}

.co-help-badge-item strong {
  color: var(--co-text);
  font-weight: 600;
}

.co-help-badge-tip {
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-size: 12px;
  line-height: 1.45;
}
</style>
