<script setup lang="ts">
// What bean remembered with a reply, as small lines under it.
import { Bookmark, TriangleAlert } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { useDeclineMemory } from '@/composables/useMemories'
import { formatDay } from '@/lib/formatDay'
import type { UiMessage } from '@/lib/types'

defineProps<{ message: UiMessage }>()

const { mutate: decline, isPending, variables } = useDeclineMemory()
</script>

<template>
  <ul
    v-if="message.memories?.length || message.memoryProblem"
    class="space-y-0.5 text-xs text-muted-foreground"
    aria-label="Memory"
  >
    <li v-for="note in message.memories" :key="note.id" class="flex items-start gap-2">
      <Bookmark class="mt-1.5 size-3 shrink-0" aria-hidden="true" />
      <span class="py-1">
        Remembered: {{ note.content }}
        <template v-if="note.ends_on">(until {{ formatDay(note.ends_on) }})</template>
      </span>
      <Button
        size="xs"
        variant="ghost"
        :aria-label="`Forget: ${note.content}`"
        :disabled="isPending && variables === note.id"
        @click="decline(note.id)"
      >
        Forget
      </Button>
    </li>
    <li v-if="message.memoryProblem" class="flex items-start gap-2">
      <TriangleAlert class="mt-1.5 size-3 shrink-0" aria-hidden="true" />
      <span class="py-1">{{ message.memoryProblem }}</span>
    </li>
  </ul>
</template>
