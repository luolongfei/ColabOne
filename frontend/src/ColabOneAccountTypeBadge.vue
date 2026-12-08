<script setup lang="ts">
import { t } from "./i18n";
import type { ColabOneSnapshot } from "./types";

defineProps<{ accountType: ColabOneSnapshot["account"]["account_type"] }>();
</script>

<template>
  <span
    v-if="accountType"
    class="co-account-type-badge"
    :class="`is-${accountType}`"
    :title="t('accountType.manualHint')"
    data-testid="account-type-badge"
  >{{ t(`accountType.${accountType}`) }}</span>
</template>

<style scoped>
.co-account-type-badge {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  margin-inline-start: 6px;
  padding: 1px 7px;
  border-radius: 5px;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  vertical-align: middle;
  color: var(--co-secondary-text);
  background: color-mix(in srgb, currentColor 10%, transparent);
}
.co-account-type-badge.is-pro {
  color: var(--co-accent-strong);
}
.co-account-type-badge.is-ultra {
  color: light-dark(#6f42a8, #c9a2ff);
}
</style>
