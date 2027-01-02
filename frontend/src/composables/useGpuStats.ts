import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { gpuStats } from '@/schemas/gpuStats'
import { useApi } from './useApi'

// The GPUs are measured every 30 seconds.
const POLL_MS = 15_000

// Only used inside the open panel, so nothing is polled while it's closed.
export const useGpuStats = () =>
  useApi({
    queryKey: queryKeys.gpuStats,
    queryFn: () => apiClient('/api/gpu-stats', gpuStats),
    refetchInterval: POLL_MS,
    staleTime: 0,
  })
