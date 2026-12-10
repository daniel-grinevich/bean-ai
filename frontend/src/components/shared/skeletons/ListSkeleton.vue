<script setup lang="ts">
// Placeholder rows for a list that is loading.
import { Skeleton } from '@/components/ui/skeleton'

withDefaults(defineProps<{ rows?: number }>(), { rows: 5 })
</script>

<template>
  <div class="space-y-2" aria-busy="true" aria-label="Loading">
    <Skeleton v-for="i in rows" :key="i" class="h-8 w-full" />
  </div>
</template>
