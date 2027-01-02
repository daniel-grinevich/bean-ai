import { useEventListener, useResizeObserver } from '@vueuse/core'
import { computed, type Ref, ref, watch } from 'vue'

// Close enough to the end to count as being there, in px.
const NEAR_END = 80

// Keeps a scroll area at its end while its content or the area itself changes size, until the user
// scrolls up. It starts again when they return to the end.
export function useFollowEnd(scrollEl: Ref<HTMLElement | null>, contentHeight: () => number) {
  const following = ref(true)
  const nearEnd = ref(true)
  let last = { top: 0, height: 0 }

  function onScroll() {
    const el = scrollEl.value
    if (!el) return
    const { scrollTop: top, scrollHeight: height, clientHeight } = el
    const distance = height - top - clientHeight
    // Only the user moves up without the content getting shorter. Judging by distance alone would
    // stop following whenever a tall block (a table) arrives in one go.
    const movedUp = top < last.top && height >= last.height
    nearEnd.value = distance <= NEAR_END
    if (distance <= 1) following.value = true
    else if (movedUp) following.value = false
    else if (nearEnd.value && top > last.top) following.value = true
    last = { top, height }
  }

  function toEnd(behavior: ScrollBehavior = 'auto') {
    following.value = true
    scrollEl.value?.scrollTo({ top: scrollEl.value.scrollHeight, behavior })
  }
  function stop() {
    following.value = false
  }
  function keepUp() {
    if (following.value) toEnd()
  }

  useEventListener(scrollEl, 'scroll', onScroll, { passive: true })
  useResizeObserver(scrollEl, keepUp)
  watch(contentHeight, keepUp, { flush: 'post' })

  return { following, away: computed(() => !following.value && !nearEnd.value), toEnd, stop }
}
