<script setup lang="ts">
import { Check, ChevronDown } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { agentName, useAgents, useSelectedAgent } from '@/composables/useAgents'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const agents = useAgents()
const selected = useSelectedAgent()
</script>

<template>
  <DropdownMenu v-if="agents.data.value">
    <DropdownMenuTrigger as-child>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        class="-ml-2 h-6 gap-1 px-2 text-xs font-normal text-muted-foreground"
        aria-label="Choose agent"
      >
        {{ selected ? agentName(selected) : 'Agent' }}
        <ChevronDown class="size-3" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="start" class="min-w-64">
      <DropdownMenuLabel>Agent</DropdownMenuLabel>
      <DropdownMenuSeparator />
      <DropdownMenuItem
        v-for="a in agents.data.value.agents"
        :key="a.id"
        class="items-start"
        @select="ui.agent = a.id"
      >
        <Check class="mt-0.5 size-4" :class="a.id === selected ? 'opacity-100' : 'opacity-0'" />
        <span class="flex flex-1 flex-col">
          <span>{{ agentName(a.id) }}</span>
          <span v-if="a.description" class="text-xs text-muted-foreground">{{
            a.description
          }}</span>
        </span>
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
