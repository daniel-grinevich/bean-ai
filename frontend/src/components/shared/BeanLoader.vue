<script setup lang="ts">
// The loading state for anything bigger than a line: a turning bean and what is happening.
// Lists and pickers keep their skeletons, which hold the shape of what's coming.
import AsciiBean from '@/components/shared/AsciiBean.vue'

defineProps<{ label: string; rows?: number }>()
</script>

<template>
  <div role="status" class="flex items-center gap-4">
    <AsciiBean :rows="rows" class="text-[0.4375rem]" />
    <span class="font-mono text-xs text-muted-foreground">{{ label }}</span>
  </div>
</template>
