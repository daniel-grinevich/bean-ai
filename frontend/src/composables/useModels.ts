import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { useUiStore } from '@/stores/ui'
import { modelList } from '@/schemas/model'
import { useApi } from './useApi'
import { useGpuLockStatus } from './useGpuLock'

export function useModels() {
  const lock = useGpuLockStatus()
  const query = useApi({
    queryKey: queryKeys.models,
    queryFn: () => apiClient('/api/models', modelList),
    // Short, because the GPUs can switch models at any time.
    staleTime: 30_000,
  })
  // The lock is polled and this list isn't, so the lock decides which local model runs. Otherwise
  // one slow answer from the GPUs leaves every local model unavailable.
  const data = computed(() => {
    const list = query.data.value
    const gpus = lock.data.value
    if (!list || !gpus) return list
    return {
      ...list,
      models: list.models.map((m) =>
        m.provider === 'vllm' ? { ...m, available: m.id === gpus.model_id } : m,
      ),
    }
  })
  return { ...query, data }
}

// For when the GPUs turn out to run another model.
export function useRefreshModels() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: queryKeys.models })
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
