<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ seconds: number }>()
const clock = computed(
  () => `${Math.floor(props.seconds / 60)}:${String(props.seconds % 60).padStart(2, '0')}`,
)
</script>

<template>
  <span role="timer" class="font-mono text-xs tabular-nums">{{ clock }}</span>
</template>
