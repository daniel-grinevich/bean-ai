import { keepPreviousData, skipToken, useQueryClient } from '@tanstack/vue-query'
import { computed, type MaybeRefOrGetter, toValue } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import * as z from 'zod/mini'
import { apiClient } from '@/lib/apiClient'
import { conversationKey, queryKeys } from '@/lib/queryKeys'
import { newId, type UiConversation } from '@/lib/types'
import {
  conversation,
  conversationMatches,
  conversationSummaries,
  type ConversationSummary,
} from '@/schemas/conversation'
import { useChatStore } from '@/stores/chat'
import { useApi, useApiMutation } from './useApi'

const conversationPath = (id: string) => `/api/conversations/${encodeURIComponent(id)}`

async function fetchConversation(id: string): Promise<UiConversation> {
  const c = await apiClient(conversationPath(id), conversation)
  return {
    ...c,
    messages: c.messages.map((m) => ({ ...m, id: newId(), status: 'done' as const })),
  }
}

// The conversation in the URL (/c/:conversationId), or null on the new-chat page.
export function useCurrentConversationId() {
  const route = useRoute()
  return computed(() => {
    const id = route.params.conversationId
    return typeof id === 'string' ? id : null
  })
}

export function useConversations() {
  return useApi({
    queryKey: queryKeys.conversations.list(),
    queryFn: () => apiClient('/api/conversations', conversationSummaries),
  })
}

// Chats whose title or messages contain the words. The last results stay while the next ones load.
export function useConversationSearch(query: MaybeRefOrGetter<string>) {
  return useApi(() => {
    const text = toValue(query).trim()
    return {
      queryKey: queryKeys.conversations.search(text),
      queryFn: text
        ? ({ signal }: { signal: AbortSignal }) =>
            apiClient('/api/conversations/search', conversationMatches, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ query: text }),
              signal,
            })
        : skipToken,
      placeholderData: text ? keepPreviousData : undefined,
      // A chat can change between two searches.
      staleTime: 0,
    }
  })
}

// A conversation's messages. Without an id this is the new chat's draft, which only ever lives in
// the cache. While a reply streams into a conversation the cache is the source of truth, so it
// isn't fetched either.
export function useConversation(id: MaybeRefOrGetter<string | null>) {
  const chat = useChatStore()
  return useApi(() => {
    const current = toValue(id)
    return {
      queryKey: conversationKey(current),
      queryFn:
        current !== null && chat.streamingConversationId !== current
          ? () => fetchConversation(current)
          : skipToken,
      // This client is the only writer while it's open, so local updates stay authoritative.
      staleTime: Infinity,
      structuralSharing: false,
    }
  })
}

export function useDeleteConversation() {
  const queryClient = useQueryClient()
  const router = useRouter()
  const currentId = useCurrentConversationId()
  const listKey = queryKeys.conversations.list()

  return useApiMutation({
    mutationFn: (id: string) =>
      apiClient(conversationPath(id), z.undefined(), { method: 'DELETE' }),
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: listKey })
      const previous = queryClient.getQueryData<ConversationSummary[]>(listKey)
      queryClient.setQueryData<ConversationSummary[]>(listKey, (list) =>
        list?.filter((c) => c.id !== id),
      )
      if (currentId.value === id) void router.push('/')
      return { previous }
    },
    onError: (err, _id, ctx) => {
      queryClient.setQueryData(listKey, ctx?.previous)
      toast.error('Could not delete the conversation', { description: err.message })
    },
    onSuccess: (_data, id) => {
      queryClient.removeQueries({ queryKey: queryKeys.conversations.detail(id) })
      toast.success('Conversation deleted')
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: listKey }),
  })
}
