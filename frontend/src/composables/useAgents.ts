import { computed } from 'vue'
import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { useUiStore } from '@/stores/ui'
import type { AgentList } from '@/types/agent'
import { useApi } from './useApi'

export function useAgents() {
  return useApi({
    queryKey: queryKeys.agents,
    queryFn: () => apiClient<AgentList>('/api/agents'),
    staleTime: 5 * 60_000,
  })
}

// The agent to send with: the saved choice if the server still offers it, else the server default.
// Null until the list loads, which lets the server pick its default.
export function useSelectedAgent() {
  const ui = useUiStore()
  const agents = useAgents()
  return computed(() => {
    const list = agents.data.value
    if (!list) return null
    return list.agents.some((a) => a.id === ui.agent) ? ui.agent : list.default
  })
}

// agents.yaml ids are kebab-case ("senior-dev-daniel"); show them as names ("Senior Dev Daniel").
export function agentName(id: string) {
  return id
    .split('-')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}
