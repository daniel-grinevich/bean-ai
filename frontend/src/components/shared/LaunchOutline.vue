<script setup lang="ts">
// Evenly spaced outlines that fly out from a box while something in it has the focus. Put it first
// in a `group/launch relative` element. The box itself needs a solid background, which keeps the
// middle blank. The parent leaves 1.5rem free around the box, so they never run into anything.
const RINGS = 2
</script>

<template>
  <div class="pointer-events-none absolute inset-0" aria-hidden="true">
    <span v-for="n in RINGS" :key="n" class="launch-ring" :style="{ '--n': n, '--o': 0.6 / n }" />
  </div>
</template>

<style scoped>
.launch-ring {
  --gap: 0.5rem;
  position: absolute;
  inset: 0;
  border: 1.5px solid var(--primary);
  border-radius: 1rem;
  opacity: 0;
  transition:
    inset 200ms ease-in,
    border-radius 200ms ease-in,
    opacity 200ms ease-in;
}
/* Closer together on a phone, which has little room beside the box. */
@media (width < 40rem) {
  .launch-ring {
    --gap: 0.375rem;
  }
}
:is(.group\/launch):focus-within .launch-ring {
  inset: calc(var(--n) * var(--gap) * -1);
  border-radius: calc(1rem + var(--n) * var(--gap));
  opacity: var(--o);
  transition-duration: 620ms, 620ms, 260ms;
  transition-timing-function: cubic-bezier(0.16, 1, 0.3, 1);
  transition-delay: calc((var(--n) - 1) * 45ms);
}
@media (prefers-reduced-motion: reduce) {
  .launch-ring,
  :is(.group\/launch):focus-within .launch-ring {
    transition: none;
  }
}
</style>
