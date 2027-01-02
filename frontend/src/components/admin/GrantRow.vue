<script setup lang="ts">
// One connection that a person or group can be given, at a level.
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { LEVELS } from '@/lib/accessText'
import { type Connection, level as levelSchema, type Level } from '@/schemas/admin'
import SwitchRow from './SwitchRow.vue'

defineProps<{
  connection: Connection
  // What this person or group was given; undefined when it's off.
  level: Level | undefined
  // Default: what the connection is.
  note?: string
  pending: boolean
}>()
const emit = defineEmits<{ give: [level: Level]; takeAway: [] }>()

function choose(value: unknown) {
  const chosen = levelSchema.safeParse(value)
  if (chosen.success) emit('give', chosen.data)
}
</script>

<template>
  <SwitchRow
    :label="connection.name"
    :note="note ?? connection.description"
    :on="level !== undefined"
    :pending="pending"
    @turn="(on) => (on ? emit('give', 'use') : emit('takeAway'))"
  >
    <Select v-if="level" :model-value="level" :disabled="pending" @update:model-value="choose">
      <SelectTrigger size="sm" :aria-label="`Level for ${connection.name}`">
        <SelectValue>{{ LEVELS[level] }}</SelectValue>
      </SelectTrigger>
      <SelectContent position="popper" align="end">
        <SelectItem v-for="(label, value) in LEVELS" :key="value" :value="value">
          {{ label }}
        </SelectItem>
      </SelectContent>
    </Select>
  </SwitchRow>
</template>
