<script setup lang="ts">
// A dot and a few words about how something is doing.
defineProps<{ on: boolean }>()
</script>

<template>
  <span class="inline-flex min-w-0 items-center gap-2 text-[0.8125rem]">
    <span
      class="size-1.5 shrink-0 rounded-full"
      :class="on ? 'bg-primary' : 'bg-muted-foreground/50'"
      aria-hidden="true"
    />
    <slot />
  </span>
</template>
