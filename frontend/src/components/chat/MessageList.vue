<script setup lang="ts">
import { ArrowDown } from '@lucide/vue'
import { useVirtualizer } from '@tanstack/vue-virtual'
import { useScroll } from '@vueuse/core'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { useFollowEnd } from '@/composables/useFollowEnd'
import { useSky } from '@/composables/useSky'
import type { UiMessage } from '@/lib/types'
import ChatMessage from './ChatMessage.vue'

const props = defineProps<{
  messages: UiMessage[]
  streaming: boolean
  canRetry: boolean
  // Open at this message instead of at the end.
  jumpTo?: number | null
}>()
const emit = defineEmits<{ retry: [id: string] }>()

const scrollEl = ref<HTMLElement | null>(null)

// The message to jump to, by its id: the list can switch conversations while the hash stays the same.
const jumpTarget = computed(() =>
  props.jumpTo == null ? null : (props.messages[props.jumpTo] ?? null),
)

// A first guess; the real height is measured once the message renders.
const estimateSize = (message?: UiMessage) => (message?.role === 'user' ? 64 : 160)

// Only the messages in (and near) the viewport are mounted, so long conversations stay fast.
const virtualizer = useVirtualizer(
  computed(() => ({
    count: props.messages.length,
    getScrollElement: () => scrollEl.value,
    estimateSize: (i: number) => estimateSize(props.messages[i]),
    getItemKey: (i: number) => props.messages[i]?.id ?? i,
    // Start near the end, rather than rendering the first messages only to scroll past them.
    initialOffset: () =>
      jumpTarget.value ? 0 : props.messages.reduce((sum, m) => sum + estimateSize(m), 0),
    overscan: 6,
    paddingStart: 32,
    scrollPaddingStart: 32,
    paddingEnd: 16,
  })),
)
// Each visible row with its message (an index past the end is skipped rather than asserted).
const rows = computed(() =>
  virtualizer.value.getVirtualItems().flatMap((item) => {
    const message = props.messages[item.index]
    return message ? [{ item, message }] : []
  }),
)

function measure(el: unknown) {
  if (el instanceof Element) virtualizer.value.measureElement(el)
}

const { following, away, toEnd, stop } = useFollowEnd(scrollEl, () =>
  virtualizer.value.getTotalSize(),
)

// The stars behind the chat move as you scroll, and stretch the deeper you go. They hold still
// while the list scrolls by itself to follow a reply.
const { travel } = useSky()
const { y } = useScroll(scrollEl)
watch(y, (now, before) => {
  if (!(props.streaming && following.value)) travel(now - before, now)
})
onBeforeUnmount(() => travel(0, 0))

watch(
  () => jumpTarget.value?.id,
  async (id) => {
    if (!id || props.jumpTo == null) return
    stop()
    await nextTick()
    virtualizer.value.scrollToIndex(props.jumpTo, { align: 'start' })
  },
  { immediate: true },
)

// A new turn starts at the end. So does another conversation, unless it opens at a message.
watch(
  () => ({ first: props.messages[0]?.id, count: props.messages.length }),
  (now, old) => {
    const switched = now.first !== old.first
    if (switched ? !jumpTarget.value : now.count > old.count) toEnd()
  },
  { flush: 'post' },
)
</script>

<template>
  <!-- The margin is the room the message box's outlines need. -->
  <div class="relative mb-6 min-h-0 flex-1">
    <div
      ref="scrollEl"
      class="h-full overflow-y-auto overscroll-contain [mask-image:linear-gradient(transparent,black_1.5rem,black_calc(100%-1.5rem),transparent)] [overflow-anchor:none] focus-visible:outline-none"
      role="log"
      aria-label="Conversation"
      aria-live="polite"
      :aria-busy="streaming"
      tabindex="0"
      @keydown.end.exact="toEnd('smooth')"
    >
      <div
        class="relative mx-auto w-full max-w-[46rem] px-4"
        :style="{ height: `${virtualizer.getTotalSize()}px` }"
      >
        <div
          v-for="{ item, message } in rows"
          :key="String(item.key)"
          :ref="measure"
          :data-index="item.index"
          class="absolute inset-x-4 top-0 pb-8"
          :class="{ 'found-message': message.id === jumpTarget?.id }"
          :style="{ transform: `translateY(${item.start}px)` }"
        >
          <ChatMessage :message="message" :can-retry="canRetry" @retry="emit('retry', $event)" />
        </div>
      </div>
    </div>

    <Transition
      enter-from-class="opacity-0 translate-y-2"
      leave-to-class="opacity-0 translate-y-2"
      enter-active-class="transition"
      leave-active-class="transition"
    >
      <Button
        v-if="away"
        size="icon"
        variant="outline"
        class="absolute bottom-1 left-1/2 -translate-x-1/2 rounded-full shadow-md"
        aria-label="Scroll to latest message"
        @click="toEnd('smooth')"
      >
        <ArrowDown />
      </Button>
    </Transition>
  </div>
</template>
