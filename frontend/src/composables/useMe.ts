import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { me } from '@/schemas/me'
import { useApi } from './useApi'

// Who is logged in.
export function useMe() {
  return useApi({
    queryKey: queryKeys.me,
    queryFn: () => apiClient('/api/me', me),
    staleTime: Infinity,
  })
}
