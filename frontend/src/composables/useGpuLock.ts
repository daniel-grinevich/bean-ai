import { useQueryClient } from '@tanstack/vue-query'
import { computed, watch } from 'vue'
import { toast } from 'vue-sonner'
import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { gpuLock } from '@/schemas/gpuLock'
import { useApi, useApiMutation } from './useApi'
import { useCountdown } from './useCountdown'

const PATH = '/api/gpu-lock'
const POLL_MS = 15_000
const SWITCHING_POLL_MS = 2_000

// Who has the GPUs and what they run. Polled, because other people take and release them too.
export function useGpuLockStatus() {
  return useApi({
    queryKey: queryKeys.gpuLock,
    queryFn: () => apiClient(PATH, gpuLock),
    refetchInterval: (query) => (query.state.data?.switching ? SWITCHING_POLL_MS : POLL_MS),
    staleTime: 0,
  })
}

// The same, with countdowns that keep moving between polls.
export function useGpuLock() {
  const lock = useGpuLockStatus()

  const secondsLeft = useCountdown(
    () => lock.data.value?.seconds_left,
    () => lock.dataUpdatedAt.value,
  )
  watch(secondsLeft, (left) => {
    if (left === 0) void lock.refetch()
  })

  const switching = computed(() => lock.data.value?.switching ?? null)
  const switchSecondsLeft = useCountdown(
    () => switching.value?.seconds_left,
    () => lock.dataUpdatedAt.value,
  )

  return { lock, secondsLeft, switching, switchSecondsLeft }
}

function useLockMutation(method: 'POST' | 'DELETE', failed: string) {
  const queryClient = useQueryClient()
  return useApiMutation({
    mutationFn: () => apiClient(PATH, gpuLock, { method }),
    onSuccess: (data) => queryClient.setQueryData(queryKeys.gpuLock, data),
    onError: (err) => {
      toast.error(failed, { description: err.message })
      void queryClient.invalidateQueries({ queryKey: queryKeys.gpuLock })
    },
  })
}

// Starts loading another local model; the lock's `switching` says how it's going.
export function useSwitchModel() {
  const queryClient = useQueryClient()
  return useApiMutation({
    mutationFn: (modelId: string) =>
      apiClient(`${PATH}/switch`, gpuLock, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model_id: modelId }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.gpuLock, data)
      void queryClient.invalidateQueries({ queryKey: queryKeys.models })
    },
    onError: (err) => {
      toast.error("Couldn't switch models", { description: err.message })
      void queryClient.invalidateQueries({ queryKey: queryKeys.gpuLock })
    },
  })
}

export const useTakeGpuLock = () => useLockMutation('POST', "Couldn't take the GPUs")
export const useReleaseGpuLock = () => useLockMutation('DELETE', "Couldn't release the GPUs")
