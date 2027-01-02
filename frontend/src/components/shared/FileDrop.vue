<script setup lang="ts">
// Lets you drop files anywhere in the window. While you drag some over it, the whole screen turns
// into the target. It also stops the browser from opening a file dropped in the wrong place.
import { useEventListener } from '@vueuse/core'
import { computed, ref } from 'vue'
import AsciiBean from '@/components/shared/AsciiBean.vue'

const FRAMES = 5

// `blocked` says why files can't be dropped right now.
const { hint, blocked } = defineProps<{ hint?: string; blocked?: string }>()
const emit = defineEmits<{ files: [files: File[]] }>()

const over = ref(false)
const count = ref(1)
const title = computed(
  () => blocked ?? (count.value > 1 ? `Drop ${count.value} files` : 'Drop file'),
)

// Text dragged into the message box is left to the browser.
const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes('Files') ?? false

useEventListener(window, 'dragover', (event) => {
  if (!hasFiles(event)) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = blocked ? 'none' : 'copy'
  // Safari only gives the number once they're dropped.
  count.value = event.dataTransfer?.items.length || 1
  over.value = true
})
// No related target: the pointer left the window, or the drag was cancelled.
useEventListener(window, 'dragleave', (event) => {
  if (!event.relatedTarget) over.value = false
})
useEventListener(window, 'drop', (event) => {
  over.value = false
  if (!hasFiles(event)) return
  event.preventDefault()
  const files = [...(event.dataTransfer?.files ?? [])]
  if (files.length && !blocked) emit('files', files)
})
</script>

<template>
  <Teleport to="body">
    <Transition
      enter-from-class="opacity-0"
      leave-to-class="opacity-0"
      enter-active-class="transition-opacity duration-150"
      leave-active-class="transition-opacity duration-150"
    >
      <!-- The pointer goes through it, so the drag is always over the page itself. -->
      <div
        v-if="over"
        role="status"
        class="pointer-events-none fixed inset-0 z-100 flex flex-col items-center justify-center gap-8 bg-account px-12 text-center text-white"
      >
        <span
          v-for="n in FRAMES"
          :key="n"
          class="frame"
          :style="{ '--n': n, '--o': 0.8 - (n - 1) * 0.16 }"
          aria-hidden="true"
        />
        <AsciiBean :rows="25" class="text-[0.4375rem] text-white!" />
        <p class="font-display text-[clamp(2rem,7vw,5.5rem)] leading-none text-balance">
          {{ title }}
        </p>
        <p v-if="hint && !blocked" class="text-balance text-white/75">{{ hint }}</p>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
/* Evenly spaced frames that fly in from the edge of the screen; the middle stays blank. */
.frame {
  --gap: clamp(0.5rem, 1.6vmin, 1rem);
  position: absolute;
  inset: calc(var(--n) * var(--gap));
  border: 1.5px solid white;
  border-radius: calc(2.5rem - var(--n) * 0.3rem);
  opacity: var(--o);
  animation: frame-in 520ms cubic-bezier(0.16, 1, 0.3, 1) calc((var(--n) - 1) * 45ms) backwards;
}
@keyframes frame-in {
  from {
    inset: 0;
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .frame {
    animation: none;
  }
}
</style>
