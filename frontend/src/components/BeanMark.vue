<script setup lang="ts">
// Bean's logo: a coffee bean as a banded planet, its bands growing towards the bottom, in the
// current text colour. public/favicon.svg is the same drawing.
import { useId } from 'vue'

defineProps<{ busy?: boolean }>()
const bean = useId()
</script>

<template>
  <svg viewBox="0 0 24 24" aria-hidden="true" :class="{ 'bean-busy': busy }">
    <mask :id="bean">
      <g transform="rotate(32 12 12)">
        <ellipse cx="12" cy="12" rx="8" ry="11.2" fill="white" />
        <path d="M12 0C6 8 18 16 12 24" fill="none" stroke="black" stroke-width="1.7" />
      </g>
    </mask>
    <path
      d="M0 1.3h24v0.8H0zM0 3.5h24v1.2H0zM0 6.1h24v1.6H0zM0 9.1h24v2.0H0zM0 12.5h24v2.4H0zM0 16.3h24v2.7H0zM0 20.2h24v3.0H0z"
      fill="currentColor"
      :mask="`url(#${bean})`"
    />
  </svg>
</template>
