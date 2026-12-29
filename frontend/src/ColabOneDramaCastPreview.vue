<script setup lang="ts">
import { computed } from "vue";
import {
  colabOneDramaCast,
  colabOneDramaRefs,
  type ColabOneDramaPlan,
  type ColabOneDramaRole,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";

const props = defineProps<{
  plan?: ColabOneDramaPlan;
  shot: ColabOneDramaShot;
  roles: ColabOneDramaRole[];
  photos: Record<string, string>;
}>();

// A cast list for the local rehearsal, never a composite image sent to H3.
// Prefer a recognizable portrait among the actual views used for this shot.
const people = computed(() => {
  const selected = colabOneDramaRefs(props.shot, props.roles, props.plan);
  return colabOneDramaCast(props.shot).flatMap((id) => {
    const role = props.roles.find((r) => r.id === id);
    if (!role) return [];
    const refs = selected.filter((r) => r.name === role.name);
    const key =
      refs.find((r) => r.photo === role.photos[0])?.photo ?? refs[0]?.photo;
    return [{ id, name: role.name, image: key && props.photos[key] }];
  });
});
</script>

<template>
  <span class="co-drama-ensemble" :class="{ 'is-crowded': people.length > 4 }">
    <span
      v-for="person in people.slice(0, 9)"
      :key="person.id"
      class="co-ensemble-member"
      :title="person.name"
    >
      <img v-if="person.image" :src="person.image" :alt="person.name" />
      <span v-else>{{ person.name }}</span>
    </span>
    <span v-if="people.length > 9" class="co-ensemble-member">
      另有 {{ people.length - 9 }} 人
    </span>
  </span>
</template>
