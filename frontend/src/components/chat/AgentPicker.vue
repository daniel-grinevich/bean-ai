<script setup lang="ts">
import { computed } from 'vue'
import OptionPicker from '@/components/shared/OptionPicker.vue'
import { agentName, useAgents, useSelectedAgent } from '@/composables/useAgents'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const agents = useAgents()
const current = useSelectedAgent()
const selected = computed({ get: () => current.value, set: (id) => (ui.agent = id) })
</script>

<template>
  <OptionPicker
    v-model="selected"
    label="Agent"
    :options="agents.data.value?.agents"
    :loading="agents.isLoading.value"
    :error="agents.error.value"
    @retry="agents.refetch()"
  >
    <template #value="{ option }">{{ agentName(option.id) }}</template>
    <template #option="{ option }">
      <span class="flex flex-col gap-0.5">
        <span class="font-medium">{{ agentName(option.id) }}</span>
        <span v-if="option.description" class="line-clamp-2 text-xs text-muted-foreground">
          {{ option.description }}
        </span>
      </span>
    </template>
  </OptionPicker>
</template>
