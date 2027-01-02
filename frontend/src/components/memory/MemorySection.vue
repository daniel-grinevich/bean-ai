<script setup lang="ts" generic="T extends MemoryNote">
// One kind of memory: what it is, and its notes with one action each. The `details` slot goes under
// a note.
import { useId } from 'vue'
import { Button } from '@/components/ui/button'
import type { MemoryNote } from '@/schemas/memory'

defineProps<{
  title: string
  description: string
  notes: T[]
  action: string
  // The note whose action is running.
  pendingId?: string
}>()
const emit = defineEmits<{ act: [id: string] }>()

defineSlots<{ details?(props: { note: T }): unknown }>()

const headingId = useId()
</script>

<template>
  <section :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-sm font-medium">{{ title }}</h2>
    <p class="mt-1 text-sm text-muted-foreground">{{ description }}</p>
    <ul v-if="notes.length" class="mt-3 divide-y divide-border border-y border-border">
      <li v-for="note in notes" :key="note.id" class="flex items-start gap-3 py-2 text-sm">
        <div class="min-w-0 flex-1 py-1 break-words">
          {{ note.content }}
          <slot name="details" :note="note" />
        </div>
        <Button
          size="sm"
          variant="ghost"
          class="text-muted-foreground"
          :aria-label="`${action}: ${note.content}`"
          :disabled="pendingId === note.id"
          @click="emit('act', note.id)"
        >
          {{ action }}
        </Button>
      </li>
    </ul>
    <p v-else class="mt-3 text-sm text-muted-foreground">Nothing yet.</p>
  </section>
</template>
