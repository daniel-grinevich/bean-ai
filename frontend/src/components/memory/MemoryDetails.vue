<script setup lang="ts">
// Under a fact: when it ends, and what it said before Bean tidied it, with undo.
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { formatDay } from '@/lib/formatDay'
import type { EarlierWording, MemoryFact } from '@/schemas/memory'

defineProps<{ note: MemoryFact; canUndo?: boolean; undoing?: boolean }>()
const emit = defineEmits<{ undo: [] }>()

const WHY: Record<EarlierWording['reason'], string> = {
  same: 'said the same',
  outdated: 'out of date',
}
</script>

<template>
  <div v-if="note.ends_on || note.earlier.length" class="space-y-1 text-xs text-muted-foreground">
    <p v-if="note.ends_on">Until {{ formatDay(note.ends_on) }}</p>
    <Collapsible v-if="note.earlier.length">
      <CollapsibleTrigger
        class="underline underline-offset-2"
        :aria-label="`Earlier versions: ${note.content}`"
      >
        Earlier versions ({{ note.earlier.length }})
      </CollapsibleTrigger>
      <CollapsibleContent class="space-y-1 pt-1">
        <ul class="space-y-1">
          <li v-for="(old, i) in note.earlier" :key="i">
            {{ old.content }} ({{ WHY[old.reason] }}, {{ formatDay(old.replaced_at) }})
          </li>
        </ul>
        <Button
          v-if="canUndo"
          size="xs"
          variant="outline"
          :aria-label="`Undo merge: ${note.content}`"
          :disabled="undoing"
          @click="emit('undo')"
        >
          Undo last merge
        </Button>
      </CollapsibleContent>
    </Collapsible>
  </div>
</template>
