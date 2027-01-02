<script setup lang="ts">
// The frame of every admin page: the header, a way back, and one column of sections.
import { ArrowLeft } from '@lucide/vue'
import AppHeader from '@/components/AppHeader.vue'

defineProps<{ title: string; back?: boolean }>()
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <AppHeader :title="title" />
    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="mx-auto w-full max-w-[46rem] space-y-10 px-4 pt-6 pb-16">
        <RouterLink
          v-if="back"
          to="/admin"
          class="inline-flex items-center gap-1.5 rounded-sm text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft class="size-4" aria-hidden="true" /> People and groups
        </RouterLink>
        <slot />
      </div>
    </div>
  </div>
</template>
