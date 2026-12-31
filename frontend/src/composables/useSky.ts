import { createGlobalState, usePreferredReducedMotion, useRafFn } from '@vueuse/core'
import { shallowRef } from 'vue'

// Opening a long chat scrolls thousands of px at once; don't fly through all of it.
const MAX_BACKLOG = 600
// This far down a chat the stars are stretched as far as they go.
const DEEPEST = 6000

// Where we are among the stars. One value for the whole app, so the stars behind the side panel
// and the chat move as one. They only move when someone scrolls, and nothing runs in between.
export const useSky = createGlobalState(() => {
  const offset = shallowRef(0)
  // How deep into the chat we are, 0 to 1. The deeper, the longer the lines the stars draw.
  const depth = shallowRef(0)
  const motion = usePreferredReducedMotion()
  let backlog = 0
  let wantedDepth = 0

  const { pause, resume } = useRafFn(
    ({ delta }) => {
      const ease = Math.min(1, Math.min(delta, 100) / 130)
      const step = backlog * ease
      backlog -= step
      offset.value += step
      depth.value += (wantedDepth - depth.value) * ease
      if (Math.abs(backlog) < 0.5 && Math.abs(wantedDepth - depth.value) < 0.002) pause()
    },
    { immediate: false },
  )

  // Fly along with a scroll of `px` that ended at `scrollTop`.
  function travel(px: number, scrollTop: number) {
    if (motion.value === 'reduce') return
    backlog = Math.max(-MAX_BACKLOG, Math.min(MAX_BACKLOG, backlog + px))
    wantedDepth = Math.sqrt(Math.min(1, Math.max(0, scrollTop) / DEEPEST))
    resume()
  }

  return { offset, depth, travel }
})
