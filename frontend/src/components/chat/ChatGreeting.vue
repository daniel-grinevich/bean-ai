<script setup lang="ts">
import AsciiBean from '@/components/shared/AsciiBean.vue'
</script>

<template>
  <!-- One sign: the bean, and the words beside it. -->
  <div class="@container">
    <div class="flex flex-col items-start gap-6 sm:flex-row sm:items-center sm:gap-5">
      <!-- Pulled left by the blank columns around the bean, so it lines up with what is below. -->
      <AsciiBean
        :rows="17"
        :seconds-per-rock="9"
        class="-ml-[0.2ch] neon-on text-[0.4375rem] neon [@media(max-height:560px)]:hidden"
      />
      <!-- One line, sized so the sign is as wide as the message box. -->
      <h2
        class="font-display text-[9.6cqw] leading-none whitespace-nowrap sm:text-[min(8.25cqw,3.625rem)]"
      >
        Ready to think.
      </h2>
    </div>
  </div>
</template>
