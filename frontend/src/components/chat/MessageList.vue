<script setup lang="ts">
import { ArrowDown } from '@lucide/vue'
import { useVirtualizer } from '@tanstack/vue-virtual'
import { useScroll } from '@vueuse/core'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Button } from '@/components/ui/button'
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

// Only the messages in (and near) the viewport are mounted, so long conversations stay fast.
const virtualizer = useVirtualizer(
  computed(() => ({
    count: props.messages.length,
    getScrollElement: () => scrollEl.value,
    estimateSize: (i: number) => (props.messages[i]?.role === 'user' ? 64 : 160),
    getItemKey: (i: number) => props.messages[i]?.id ?? i,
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

// Follow the reply while the user is at the bottom; stop following if they scroll up.
const { arrivedState, y } = useScroll(scrollEl, { offset: { bottom: 80 } })
const pinned = ref(true)

// The stars behind the chat move as you scroll, and stretch the deeper you go. They hold still
// while the list scrolls by itself to follow a reply.
const { travel } = useSky()
watch(y, (now, before) => {
  if (!(props.streaming && pinned.value)) travel(now - before, now)
})
onBeforeUnmount(() => travel(0, 0))
watch(
  () => arrivedState.bottom,
  (atBottom) => (pinned.value = atBottom),
)

function scrollToBottom(behavior: ScrollBehavior = 'auto') {
  const el = scrollEl.value
  if (!el || !props.messages.length) return
  virtualizer.value.scrollToIndex(props.messages.length - 1, { align: 'end' })
  // Item sizes settle after measuring; finish with a native scroll to the true bottom.
  requestAnimationFrame(() => el.scrollTo({ top: el.scrollHeight, behavior }))
}

// The message to jump to, by its id: the list can switch conversations while the hash stays the same.
const jumpTarget = computed(() =>
  props.jumpTo == null ? null : (props.messages[props.jumpTo] ?? null),
)
watch(
  () => jumpTarget.value?.id,
  async (id) => {
    if (!id || props.jumpTo == null) return
    pinned.value = false
    await nextTick()
    virtualizer.value.scrollToIndex(props.jumpTo, { align: 'start' })
  },
  { immediate: true },
)

const lastContent = computed(() => props.messages.at(-1)?.content.length ?? 0)
watch(
  () => props.messages.length,
  async (n, old) => {
    await nextTick()
    // A new turn or a freshly opened conversation jumps to the bottom, unless it opens at a message.
    if (n > (old ?? 0) && (old || !jumpTarget.value)) {
      pinned.value = true
      scrollToBottom()
    }
  },
  { immediate: true },
)
watch(lastContent, async () => {
  if (!pinned.value) return
  await nextTick()
  scrollToBottom()
})

defineExpose({ scrollToBottom })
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
        v-if="!pinned"
        size="icon"
        variant="outline"
        class="absolute bottom-1 left-1/2 -translate-x-1/2 rounded-full shadow-md"
        aria-label="Scroll to latest message"
        @click="scrollToBottom('smooth')"
      >
        <ArrowDown />
      </Button>
    </Transition>
  </div>
</template>
