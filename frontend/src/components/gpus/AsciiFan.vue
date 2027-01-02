<script setup lang="ts">
// Turns as fast as the real fan, and stands still when it does.
import { useIntervalFn, usePreferredReducedMotion } from '@vueuse/core'
import { useTemplateRef } from 'vue'
import { drawFan } from '@/lib/asciiGauges'

const FRAME_MS = 60
const ROWS = 9
// Radians per second at full speed. Much faster and the blades seem to turn backwards.
const FULL_SPEED = 9

const props = defineProps<{ speed: number }>()

const fan = useTemplateRef<HTMLPreElement>('fan')
const motion = usePreferredReducedMotion()
const first = drawFan(0, ROWS)

let angle = 0
useIntervalFn(() => {
  if (!fan.value || !props.speed || motion.value === 'reduce') return
  angle += (props.speed * FULL_SPEED * FRAME_MS) / 1000
  fan.value.textContent = drawFan(angle, ROWS)
}, FRAME_MS)
</script>

<template>
  <pre
    ref="fan"
    class="font-mono text-[7px] leading-none text-primary select-none"
    aria-hidden="true"
    v-text="first"
  />
</template>
