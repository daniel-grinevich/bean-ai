<script setup lang="ts">
// Placeholder lines of text, each a little shorter than the last.
import { Skeleton } from '@/components/ui/skeleton'

withDefaults(defineProps<{ lines?: number }>(), { lines: 3 })
const widths = ['w-5/6', 'w-2/3', 'w-3/4', 'w-1/2']
</script>

<template>
  <div class="space-y-2" aria-hidden="true">
    <Skeleton v-for="i in lines" :key="i" class="h-4" :class="widths[(i - 1) % widths.length]" />
  </div>
</template>
