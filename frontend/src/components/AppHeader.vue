<script setup lang="ts">
import GpuLock from '@/components/GpuLock.vue'
import SidebarToggle from '@/components/SidebarToggle.vue'
import { useSidebar } from '@/components/ui/sidebar'
import { useHealth } from '@/composables/useHealth'

defineProps<{ title?: string }>()

const { open, isMobile } = useSidebar()
const health = useHealth()
</script>

<template>
  <header class="relative flex h-14 shrink-0 items-center gap-2 px-4">
    <SidebarToggle v-if="isMobile || !open" />

    <h1 class="min-w-0 flex-1 truncate text-sm font-medium">
      {{ title }}
    </h1>

    <p role="status" class="text-[0.8125rem] text-destructive">
      {{ health.isError.value ? 'Backend offline' : '' }}
    </p>
    <GpuLock v-if="!health.isError.value" />
  </header>
</template>
