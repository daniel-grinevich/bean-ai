<script setup lang="ts">
// Text with the words someone searched for marked.
import { computed } from 'vue'

const props = defineProps<{ text: string; words: string }>()

const parts = computed(() => {
  const words = props.words.split(/\s+/).filter(Boolean)
  if (!words.length) return [props.text]
  const any = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')
  // With a group in the pattern, split() keeps the matches: they are the odd parts.
  return props.text.split(new RegExp(`(${any})`, 'gi'))
})
</script>

<template>
  <span
    ><template v-for="(part, i) in parts" :key="i"
      ><mark v-if="i % 2" class="bg-transparent font-semibold text-primary">{{ part }}</mark
      ><template v-else>{{ part }}</template></template
    ></span
  >
</template>
