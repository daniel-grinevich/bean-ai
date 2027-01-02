<script setup lang="ts">
// A row that opens something.
import { ChevronRight } from '@lucide/vue'

defineProps<{ to: string; label: string; note: string }>()
</script>

<template>
  <RouterLink
    :to="to"
    class="flex items-center gap-3 rounded-sm py-3 text-sm outline-none hover:bg-muted/50 focus-visible:ring-2 focus-visible:ring-ring"
  >
    <span class="min-w-0 flex-1 truncate">{{ label }}</span>
    <span class="shrink-0 text-muted-foreground">{{ note }}</span>
    <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
  </RouterLink>
</template>
