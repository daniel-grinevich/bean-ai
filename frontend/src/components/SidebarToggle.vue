<script setup lang="ts">
// Opens or closes the side panel. The panel has one to close it; the chat header has one to open
// it again, which shows only while the panel is closed.
import { PanelLeftClose, PanelLeftOpen } from '@lucide/vue'
import { computed, nextTick } from 'vue'
import IconButton from '@/components/shared/IconButton.vue'
import { Kbd } from '@/components/ui/kbd'
import { useSidebar } from '@/components/ui/sidebar'

const { open, openMobile, isMobile, toggleSidebar } = useSidebar()
const isOpen = computed(() => (isMobile.value ? openMobile.value : open.value))
const label = computed(() => (isOpen.value ? 'Close side panel' : 'Open side panel'))

async function toggle(event: MouseEvent) {
  toggleSidebar()
  // From the keyboard (detail 0), hand the focus to the other button. The one that is out of
  // reach ignores it. On a phone the sheet looks after the focus.
  if (event.detail !== 0 || isMobile.value) return
  await nextTick()
  document
    .querySelectorAll<HTMLElement>('[data-sidebar-toggle]')
    .forEach((button) => button.focus())
}
</script>

<template>
  <IconButton
    :label="label"
    class="text-muted-foreground aria-expanded:not-hover:bg-transparent aria-expanded:not-hover:text-muted-foreground"
    data-sidebar-toggle
    :aria-expanded="isOpen"
    @click="toggle"
  >
    <PanelLeftClose v-if="isOpen" />
    <PanelLeftOpen v-else />
    <template #tooltip>{{ label }} <Kbd v-if="!isMobile" class="ml-1">⌘B</Kbd></template>
  </IconButton>
</template>
