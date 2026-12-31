import { useIntervalFn, useNow } from '@vueuse/core'
import { computed, type MaybeRefOrGetter, toValue } from 'vue'

// Seconds left, ticking down from `seconds` as it stood at `since` (epoch ms). Null stays null.
export function useCountdown(
  seconds: MaybeRefOrGetter<number | null | undefined>,
  since: MaybeRefOrGetter<number>,
) {
  const now = useNow({ scheduler: (tick) => useIntervalFn(tick, 1000) })
  return computed(() => {
    const left = toValue(seconds)
    if (left == null) return null
    const age = Math.max(0, now.value.getTime() - toValue(since))
    return Math.max(0, Math.round(left - age / 1000))
  })
}
