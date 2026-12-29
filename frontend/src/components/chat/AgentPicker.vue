<script setup lang="ts">
import AsyncState from '@/components/shared/AsyncState.vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { agentName, useAgents, useSelectedAgent } from '@/composables/useAgents'
import { useUiStore } from '@/stores/ui'
import PickerError from './PickerError.vue'

const ui = useUiStore()
const agents = useAgents()
const selected = useSelectedAgent()

function choose(value: unknown) {
  if (typeof value === 'string') ui.agent = value
}
</script>

<template>
  <AsyncState
    :data="agents.data.value"
    :loading="agents.isLoading.value"
    :error="agents.error.value"
    @retry="agents.refetch()"
  >
    <template #loading><Skeleton class="h-4 w-24" aria-label="Loading agents" /></template>
    <template #error="{ error, retry }">
      <PickerError label="Agents" :error="error" @retry="retry" />
    </template>
    <template #default="{ data }">
      <Select :model-value="selected ?? undefined" @update:model-value="choose">
        <SelectTrigger
          size="sm"
          class="-ml-2 h-6 border-transparent bg-transparent px-2 text-xs text-muted-foreground shadow-none dark:bg-transparent"
          aria-label="Choose agent"
        >
          <!-- The trigger shows the name only; the items also carry a description. -->
          <SelectValue placeholder="Agent">{{
            selected ? agentName(selected) : 'Agent'
          }}</SelectValue>
        </SelectTrigger>
        <SelectContent position="popper" align="start" class="min-w-64">
          <SelectLabel>Agent</SelectLabel>
          <SelectItem v-for="a in data.agents" :key="a.id" :value="a.id" class="items-start">
            <span class="flex flex-col">
              <span>{{ agentName(a.id) }}</span>
              <span v-if="a.description" class="text-xs text-muted-foreground">
                {{ a.description }}
              </span>
            </span>
          </SelectItem>
        </SelectContent>
      </Select>
    </template>
  </AsyncState>
</template>
