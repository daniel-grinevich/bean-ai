<script setup lang="ts">
// A coffee bean that rocks from side to side: on the new-chat page, and as a loading state. It
// writes straight to the <pre>, so a frame costs no Vue render. It holds still for people who
// asked for less motion.
import { useIntervalFn, usePreferredReducedMotion } from '@vueuse/core'
import { useTemplateRef, watchEffect } from 'vue'
import { drawBean } from '@/lib/asciiBean'

const FRAME_MS = 80
// It rocks around the turn that shows the groove best, and never far enough to hide it.
const FACING = -0.4
const SWING = 0.45

const { rows = 9, secondsPerRock = 3 } = defineProps<{ rows?: number; secondsPerRock?: number }>()

const bean = useTemplateRef<HTMLPreElement>('bean')
const motion = usePreferredReducedMotion()

const first = drawBean(FACING, rows)
let seconds = 0
const { pause, resume } = useIntervalFn(() => {
  if (document.hidden || !bean.value) return
  seconds += FRAME_MS / 1000
  const swing = Math.sin((2 * Math.PI * seconds) / secondsPerRock)
  bean.value.textContent = drawBean(FACING + SWING * swing, rows)
}, FRAME_MS)
watchEffect(() => (motion.value === 'reduce' ? pause() : resume()))
</script>

<template>
  <pre
    ref="bean"
    class="font-mono leading-none text-primary select-none"
    aria-hidden="true"
    v-text="first"
  />
</template>
