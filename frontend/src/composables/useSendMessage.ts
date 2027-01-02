import { useQueryClient } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { ApiError } from '@/lib/apiError'
import { streamChat } from '@/lib/chatStream'
import { conversationKey, queryKeys } from '@/lib/queryKeys'
import { newId, type UiConversation, type UiMessage } from '@/lib/types'
import type { Attachment } from '@/schemas/attachment'
import type { ChatRequest } from '@/schemas/chat'
import type { ConversationSummary } from '@/schemas/conversation'
import { useChatStore } from '@/stores/chat'
import { useApiMutation } from './useApi'
import { useSelectedAgent } from './useAgents'
import { useCurrentConversationId } from './useConversations'
import { useSelectedModel } from './useModels'

interface SendVariables {
  text: string
  conversationId: string | null
  attachments?: Attachment[]
}

interface SendResult {
  conversationId: string | null
}

class StreamError extends Error {}

const titleFrom = (text: string) => (text.length > 60 ? `${text.slice(0, 57)}…` : text)

// Sends a message and streams the reply straight into the query cache: into the conversation's
// entry, or into the new-chat draft until the server's `start` event gives the conversation an id.
export function useSendMessage() {
  const queryClient = useQueryClient()
  const chat = useChatStore()
  const router = useRouter()
  const currentId = useCurrentConversationId()
  const model = useSelectedModel()
  const agent = useSelectedAgent()

  function patchMessage(
    conversationId: string | null,
    messageId: string,
    patch: (m: UiMessage) => Partial<UiMessage>,
  ) {
    queryClient.setQueryData<UiConversation>(
      conversationKey(conversationId),
      (c) =>
        c && {
          ...c,
          messages: c.messages.map((m) => (m.id === messageId ? { ...m, ...patch(m) } : m)),
        },
    )
  }

  function appendMessages(conversationId: string | null, title: string, messages: UiMessage[]) {
    queryClient.setQueryData<UiConversation>(conversationKey(conversationId), (c) =>
      c
        ? { ...c, messages: [...c.messages, ...messages], updated_at: new Date().toISOString() }
        : { id: conversationId, title, updated_at: new Date().toISOString(), messages },
    )
  }

  // Error, not ApiError: a stream can also fail with a StreamError.
  return useApiMutation<SendResult, Error, SendVariables>({
    mutationFn: async ({ text, conversationId, attachments = [] }) => {
      const controller = new AbortController()
      chat.controller = controller

      const user: UiMessage = {
        id: newId(),
        role: 'user',
        content: text,
        status: 'done',
        attachments,
      }
      const reply: UiMessage = { id: newId(), role: 'assistant', content: '', status: 'streaming' }
      let id = conversationId
      if (id) appendMessages(id, titleFrom(text), [user, reply])
      else queryClient.setQueryData<UiConversation>(conversationKey(null), draftWith([user, reply]))
      chat.streamingConversationId = id

      try {
        const request: ChatRequest = {
          message: text,
          conversation_id: id,
          model: model.value,
          agent: agent.value,
          attachment_ids: attachments.map((a) => a.id),
        }
        for await (const ev of streamChat(request, controller.signal)) {
          // The server claimed or renewed the GPU lock before it sent `start`.
          if (ev.event === 'start')
            void queryClient.invalidateQueries({ queryKey: queryKeys.gpuLock })
          if (ev.event === 'start' && !id) {
            const newConversationId = ev.data.conversation_id
            id = newConversationId
            chat.streamingConversationId = id
            // Move the draft's messages to the conversation's own entry.
            const draft = queryClient.getQueryData<UiConversation>(conversationKey(null))
            appendMessages(id, titleFrom(text), draft?.messages ?? [user, reply])
            queryClient.setQueryData<ConversationSummary[]>(
              queryKeys.conversations.list(),
              (list) => [
                {
                  id: newConversationId,
                  title: titleFrom(text),
                  updated_at: new Date().toISOString(),
                  message_count: 1,
                },
                ...(list ?? []),
              ],
            )
            // Navigate first, so the new-chat page never shows the emptied draft.
            if (currentId.value === null) await router.replace(`/c/${id}`)
            queryClient.removeQueries({ queryKey: conversationKey(null) })
          } else if (ev.event === 'delta') {
            const delta = ev.data.text
            patchMessage(id, reply.id, (m) => ({ content: m.content + delta }))
          } else if (ev.event === 'memory') {
            const { saved, problem } = ev.data
            patchMessage(id, reply.id, () => ({ memories: saved, memoryProblem: problem }))
          } else if (ev.event === 'error') {
            throw new StreamError(ev.data.message)
          } else if (ev.event === 'done') {
            break
          }
        }
        patchMessage(id, reply.id, () => ({ status: 'done' }))
        return { conversationId: id }
      } catch (err) {
        if (controller.signal.aborted) {
          patchMessage(id, reply.id, () => ({ status: 'stopped' }))
          return { conversationId: id }
        }
        const message = err instanceof Error ? err.message : String(err)
        patchMessage(id, reply.id, () => ({ status: 'error', error: message }))
        throw err
      } finally {
        chat.controller = null
        chat.streamingConversationId = null
      }
    },
    onError: (err) => {
      const offline = err instanceof ApiError && err.status === 0
      toast.error(offline ? 'Could not reach the server' : 'Bean hit an error', {
        description: offline ? 'Check that the backend is running.' : err.message,
      })
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.gpuLock })
      return queryClient.invalidateQueries({ queryKey: queryKeys.conversations.list() })
    },
  })
}

const draftWith = (messages: UiMessage[]): UiConversation => ({
  id: null,
  title: '',
  updated_at: new Date().toISOString(),
  messages,
})

// Removes a failed reply and the user message before it, returning that message.
export function useDiscardFailedTurn() {
  const queryClient = useQueryClient()

  return (conversationId: string | null, replyId: string): UiMessage | null => {
    const key = conversationKey(conversationId)
    const messages = queryClient.getQueryData<UiConversation>(key)?.messages
    if (!messages) return null
    const index = messages.findIndex((m) => m.id === replyId)
    const user = messages[index - 1]
    if (index < 1 || user?.role !== 'user') return null
    const rest = messages.filter((_, i) => i !== index && i !== index - 1)
    queryClient.setQueryData<UiConversation>(key, (c) => c && { ...c, messages: rest })
    return user
  }
}
