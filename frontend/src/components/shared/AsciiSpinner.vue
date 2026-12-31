<script setup lang="ts">
// A one-character spinner, for a line of text. BeanLoader is the bigger one.
import { useIntervalFn, usePreferredReducedMotion } from '@vueuse/core'
import { computed, ref } from 'vue'

const FRAMES = ['·', '+', '*', '#', '*', '+']

const motion = usePreferredReducedMotion()
const tick = ref(0)
useIntervalFn(() => tick.value++, 140)
const frame = computed(() => (motion.value === 'reduce' ? '*' : FRAMES[tick.value % FRAMES.length]))
</script>

<template>
  <span class="inline-block w-[1ch] shrink-0 font-mono text-primary" aria-hidden="true">{{
    frame
  }}</span>
</template>
