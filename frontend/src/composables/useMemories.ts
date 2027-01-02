import { useQueryClient } from '@tanstack/vue-query'
import { toast } from 'vue-sonner'
import * as z from 'zod/mini'
import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import type { UiConversation } from '@/lib/types'
import { memoryList } from '@/schemas/memory'
import { useApi, useApiMutation } from './useApi'

// Everything bean remembers about you and your work.
export function useMemories() {
  return useApi({
    queryKey: queryKeys.memories,
    queryFn: () => apiClient('/api/memories', memoryList),
    // Any reply can add to it.
    staleTime: 0,
  })
}

// Makes bean forget a fact and not learn it again.
export function useDeclineMemory() {
  const queryClient = useQueryClient()

  return useApiMutation({
    mutationFn: (id: string) =>
      apiClient(`/api/memories/${id}/decline`, z.undefined(), { method: 'POST' }),
    onSuccess: (_, id) => {
      // The note under the reply, in whichever chat it is.
      queryClient.setQueriesData<UiConversation>(
        { queryKey: queryKeys.conversations.details() },
        (c) =>
          c && {
            ...c,
            messages: c.messages.map((m) => ({
              ...m,
              memories: m.memories?.filter((note) => note.id !== id),
            })),
          },
      )
      return queryClient.invalidateQueries({ queryKey: queryKeys.memories })
    },
    onError: (err) => toast.error("Couldn't forget that", { description: err.message }),
  })
}

// Brings back the facts that a merged one replaced. Bean won't merge them again.
export function useUndoMerge() {
  const queryClient = useQueryClient()

  return useApiMutation({
    mutationFn: (id: string) =>
      apiClient(`/api/memories/${id}/undo`, z.undefined(), { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.memories }),
    onError: (err) => toast.error("Couldn't undo that", { description: err.message }),
  })
}

// Deletes a memory for good. Bean may learn it again.
export function useDeleteMemory() {
  const queryClient = useQueryClient()

  return useApiMutation({
    mutationFn: (id: string) =>
      apiClient(`/api/memories/${id}`, z.undefined(), { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.memories }),
    onError: (err) => toast.error("Couldn't delete that", { description: err.message }),
  })
}
