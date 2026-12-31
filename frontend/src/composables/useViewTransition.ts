import { usePreferredReducedMotion } from '@vueuse/core'
import { nextTick, readonly, ref, watch, type Ref } from 'vue'

// Follows `source`, but changes inside a view transition: the browser photographs the page before
// and after, and animates between the two. What moves is named in style.css. Without browser
// support, or for people who asked for less motion, the change is instant.
export function useViewTransition(source: Ref<boolean>) {
  const shown = ref(source.value)
  const motion = usePreferredReducedMotion()

  watch(source, (value) => {
    // The photos are painted over everything, so never while the phone's side panel is open.
    const covered = document.querySelector('[data-sidebar=sidebar][data-mobile=true]')
    if (!document.startViewTransition || motion.value === 'reduce' || covered) {
      shown.value = value
      return
    }
    const transition = document.startViewTransition(() => {
      shown.value = source.value
      return nextTick()
    })
    // Rejects when the browser skips the animation (a hidden tab, or a newer transition). The
    // change itself still happens.
    transition.ready.catch(() => {})
  })

  return readonly(shown)
}
