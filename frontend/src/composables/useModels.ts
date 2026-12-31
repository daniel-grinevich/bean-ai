import { computed } from 'vue'
import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { useUiStore } from '@/stores/ui'
import { modelList } from '@/schemas/model'
import { useApi } from './useApi'

export function useModels() {
  return useApi({
    queryKey: queryKeys.models,
    queryFn: () => apiClient('/api/models', modelList),
    // Short, because the GPUs can switch models at any time.
    staleTime: 30_000,
  })
}

export function useModelLabel() {
  const models = useModels()
  return (id: string | null) => models.data.value?.models.find((m) => m.id === id)?.label ?? id
}

// The model to send with: the saved choice, or the server default if that was never made, is gone
// or has no key. A local model stays chosen while it isn't running: a chat that was meant to stay at
// home must not move to a cloud provider by itself. Null until the list loads.
export function useSelectedModelInfo() {
  const ui = useUiStore()
  const models = useModels()
  return computed(() => {
    const list = models.data.value
    const saved = list?.models.find((m) => m.id === ui.model)
    if (saved && (saved.available || saved.provider === 'vllm')) return saved
    return list?.models.find((m) => m.id === list.default) ?? null
  })
}

// Null lets the server pick its default.
export function useSelectedModel() {
  const info = useSelectedModelInfo()
  return computed(() => info.value?.id ?? null)
}
