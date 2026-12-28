<script setup lang="ts">
import { computed } from "vue";
import type { ColabOneDramaPlan } from "./colabOneShortDrama";
import {
  colabOneDramaRepeatedStills,
  colabOneDramaUsePortraits,
} from "./colabOneDramaStills";

const props = defineProps<{
  plan: ColabOneDramaPlan;
  photos: Record<string, string>;
  disabled: boolean;
}>();
const emit = defineEmits<{ checkpoint: [] }>();
const issues = computed(() => colabOneDramaRepeatedStills(props.plan));
function replace(
  issue: ReturnType<typeof colabOneDramaRepeatedStills>[number],
) {
  if (props.disabled || !issue.changes.length) return;
  emit("checkpoint");
  colabOneDramaUsePortraits(props.plan, issue);
}
</script>

<template>
  <section v-if="issues.length" class="co-stack" aria-label="重复定妆照检查">
    <strong>多镜重复使用同一张定妆照</strong>
    <p class="co-hint">
      按照片标签检查。带场景的照片可能让人物反复回到原来的姿势。可换成中性人像，或在下方逐镜手选。
    </p>
    <div
      v-for="issue of issues"
      :key="issue.role.id + '/' + issue.photo"
      class="co-still-warning"
    >
      <img :src="photos[issue.photo]" :alt="issue.role.name" />
      <div class="co-stack">
        <b
          >{{ issue.role.name }} · {{ issue.indices.length }} 镜重复，含
          {{ issue.manual.length }} 镜手选</b
        >
        <details class="co-hint">
          <summary>查看镜号和替换范围</summary>
          <p>{{ issue.role.photoLabels?.[issue.photo] }}</p>
          <p>使用于第 {{ issue.indices.map((i) => i + 1).join("、") }} 镜</p>
          <p v-if="issue.changes.length">
            将调整第 {{ issue.changes.map((c) => c.index + 1).join("、") }} 镜
          </p>
          <p>
            跳过已锁定、已保留或缺少可用人像的镜头。保留其他手选照和原始图库，可撤销。
          </p>
        </details>
        <button
          v-if="issue.changes.length"
          class="co-btn co-small"
          type="button"
          :disabled="disabled"
          @click="replace(issue)"
        >
          {{ issue.changes.length }} 镜改用中性人像{{
            issue.changes.some((c) => issue.manual.includes(c.index))
              ? "（含手选）"
              : ""
          }}
        </button>
        <p v-else class="co-hint">
          没有可调整的镜头，请检查锁定状态和头部参考照。
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.co-still-warning {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  overflow-wrap: anywhere;
}
.co-still-warning > img {
  width: 64px;
  height: 90px;
  object-fit: contain;
  background: var(--co-track);
  border-radius: 6px;
}
</style>
