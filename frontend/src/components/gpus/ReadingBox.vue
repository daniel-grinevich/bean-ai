<script setup lang="ts">
// A box with its title in the border, like in a terminal program.
defineProps<{ title: string }>()
</script>

<template>
  <!-- A fieldset is as wide as its content unless it's told not to be. -->
  <fieldset class="w-full min-w-0 rounded-md border px-3 pt-0.5 pb-2.5">
    <legend class="-ml-1.5 px-1.5 text-[0.6875rem] text-muted-foreground">{{ title }}</legend>
    <slot />
  </fieldset>
</template>
