<script setup lang="ts">
// A row with something to turn on or off. What it shows is what the server last said: it only moves
// once the change is saved.
import { useId } from 'vue'
import { Switch } from '@/components/ui/switch'

defineProps<{ label: string; note?: string; on: boolean; pending: boolean }>()
const emit = defineEmits<{ turn: [on: boolean] }>()

const id = useId()
</script>

<template>
  <div class="flex items-center gap-3 py-3 text-sm">
    <div class="min-w-0 flex-1">
      <label :for="id" class="block break-words">{{ label }}</label>
      <p v-if="note" class="mt-0.5 text-muted-foreground">{{ note }}</p>
    </div>
    <slot />
    <Switch
      :id="id"
      :model-value="on"
      :disabled="pending"
      @update:model-value="(value) => emit('turn', value)"
    />
  </div>
</template>
