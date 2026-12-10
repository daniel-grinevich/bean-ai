import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { health } from '@/schemas/health'
import { useApi } from './useApi'

export function useHealth() {
  return useApi({
    queryKey: queryKeys.health,
    queryFn: () => apiClient('/api/health', health),
    refetchInterval: 30_000,
    retry: false,
  })
}
