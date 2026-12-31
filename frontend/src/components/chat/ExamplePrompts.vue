<script setup lang="ts">
import { ArrowUpRight } from '@lucide/vue'
import { Button } from '@/components/ui/button'

defineProps<{ prompts: string[]; disabled?: boolean }>()
const emit = defineEmits<{ pick: [prompt: string] }>()
</script>

<template>
  <ul class="grid gap-x-6 sm:grid-cols-2" aria-label="Example prompts">
    <li v-for="prompt in prompts" :key="prompt">
      <Button
        variant="ghost"
        :disabled="disabled"
        class="group h-10 w-full justify-start gap-2 px-4 font-normal text-muted-foreground hover:bg-transparent hover:text-foreground dark:hover:bg-transparent"
        @click="emit('pick', prompt)"
      >
        <span class="truncate">{{ prompt }}</span>
        <ArrowUpRight class="opacity-50 transition-opacity group-hover:opacity-100" />
      </Button>
    </li>
  </ul>
</template>
