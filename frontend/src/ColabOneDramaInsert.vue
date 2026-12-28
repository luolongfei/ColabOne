<script setup lang="ts">
import { ref } from "vue";
import {
  PhPlus,
  PhMicrophone,
  PhMountains,
  PhUser,
  PhTextT,
  PhFilmSlate,
} from "@phosphor-icons/vue";
import {
  colabOneDramaKinds,
  type ColabOneDramaRole,
  type ColabOneDramaKind,
} from "./colabOneShortDrama";
defineProps<{
  label: string;
  roles?: ColabOneDramaRole[];
  photos: Record<string, string>;
  inline?: boolean;
}>();
const emit = defineEmits<{
  insert: [kind: ColabOneDramaKind];
  speak: [id: string];
}>();
const menu = ref<HTMLDetailsElement>();
const symbols = {
  cutaway: PhMountains,
  reaction: PhUser,
  card: PhTextT,
  shot: PhFilmSlate,
};
function close() {
  if (menu.value) menu.value.open = false;
}
</script>
<template>
  <details
    class="co-insert"
    :class="{ 'is-inline': inline }"
    ref="menu"
    name="co-drama-gap"
  >
    <summary :aria-label="label">
      <span
        ><PhPlus /><span class="co-gap-title">{{
          inline ? "插入" : label
        }}</span></span
      >
    </summary>
    <div class="co-insert-menu">
      <div v-if="inline" class="co-row co-gap">
        <span class="co-meta">插入台词</span>
        <button
          type="button"
          class="co-person"
          aria-label="插入一句旁白"
          @click="
            close();
            emit('speak', '');
          "
        >
          <PhMicrophone />旁白
        </button>
        <button
          v-for="a in roles"
          :key="a.id"
          type="button"
          class="co-person"
          @click="
            close();
            emit('speak', a.id);
          "
        >
          <span v-if="photos[a.photos[0]]" class="co-img"
            ><img :src="photos[a.photos[0]]" alt="" /></span
          ><PhUser v-else />{{ a.name }}
        </button>
      </div>
      <div class="co-stack co-insert-split-group">
        <span v-if="inline" class="co-hint"
          >在此处拆分为新镜（后续台词顺延至下一镜）</span
        >
        <div class="co-insert-options">
          <button
            v-for="(text, kind) in colabOneDramaKinds"
            :key="kind"
            type="button"
            class="co-btn co-small"
            @click="
              close();
              emit('insert', kind);
            "
          >
            <component :is="symbols[kind]" :size="16" />{{ text }}
          </button>
        </div>
      </div>
    </div>
  </details>
</template>
