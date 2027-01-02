<script setup lang="ts">
// The padlock on the GPUs. When `locked` changes it plays the key or the snap, writing straight to
// the <pre>. People who asked for less motion see it change at once.
import { useIntervalFn, usePreferredReducedMotion } from '@vueuse/core'
import { useTemplateRef, watch } from 'vue'
import {
  drawLock,
  LOCK_SECONDS,
  locking,
  OPEN,
  SHUT,
  UNLOCK_SECONDS,
  unlocking,
} from '@/lib/asciiLock'

const FRAME_MS = 33

const props = defineProps<{ locked: boolean }>()

const picture = useTemplateRef<HTMLPreElement>('picture')
const motion = usePreferredReducedMotion()
const first = drawLock(props.locked ? SHUT : OPEN)

let started = 0
const { pause, resume } = useIntervalFn(
  () => {
    if (!picture.value) return
    const seconds = (performance.now() - started) / 1000
    picture.value.textContent = drawLock(props.locked ? locking(seconds) : unlocking(seconds))
    if (seconds >= (props.locked ? LOCK_SECONDS : UNLOCK_SECONDS)) pause()
  },
  FRAME_MS,
  { immediate: false },
)
watch(
  () => props.locked,
  () => {
    started = motion.value === 'reduce' ? -Infinity : performance.now()
    resume()
  },
)
</script>

<template>
  <pre
    ref="picture"
    class="font-mono text-[5px] leading-none select-none"
    aria-hidden="true"
    v-text="first"
  />
</template>
