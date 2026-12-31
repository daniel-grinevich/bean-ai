import { waitFor } from '@testing-library/vue'
import { http } from 'msw'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { conversationKey, queryKeys } from '@/lib/queryKeys'
import type { UiConversation } from '@/lib/types'
import type { ConversationSummary } from '@/schemas/conversation'
import { CONVERSATION, NEW_CONVERSATION_ID, REPLY } from '@/test/fixtures'
import { sse, sseResponse } from '@/test/handlers'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import { useConversation, useConversations } from './useConversations'
import { useDiscardFailedTurn, useSendMessage } from './useSendMessage'

// Mounts the composables in a component and hands them to the test.
async function setup(route = '/') {
  let api:
    | { send: ReturnType<typeof useSendMessage>; discard: ReturnType<typeof useDiscardFailedTurn> }
    | undefined
  const Host = defineComponent({
    setup() {
      api = { send: useSendMessage(), discard: useDiscardFailedTurn() }
      useConversations()
      useConversation(() => null)
      return () => h('div')
    },
  })
  const rendered = await renderWithApp(Host, { route })
  if (!api) throw new Error('Host did not mount')
  return { ...rendered, ...api }
}

const messagesIn = (c: UiConversation | undefined) =>
  c?.messages.map((m) => [m.role, m.content, m.status])

describe('useSendMessage', () => {
  it('streams a new chat into the draft, then moves it to the new conversation', async () => {
    const { send, queryClient, router } = await setup('/')
    await send.mutateAsync({ text: 'hi', conversationId: null })

    expect(router.currentRoute.value.path).toBe(`/c/${NEW_CONVERSATION_ID}`)
    const stored = queryClient.getQueryData<UiConversation>(
      queryKeys.conversations.detail(NEW_CONVERSATION_ID),
    )
    expect(messagesIn(stored)).toEqual([
      ['user', 'hi', 'done'],
      ['assistant', REPLY, 'done'],
    ])
    expect(queryClient.getQueryData(conversationKey(null))).toBeUndefined()
    await waitFor(() => {
      const list = queryClient.getQueryData<ConversationSummary[]>(queryKeys.conversations.list())
      expect(list?.map((c) => c.id)).toContain(NEW_CONVERSATION_ID)
    })
  })

  it('appends to an existing conversation without navigating', async () => {
    const { send, queryClient, router } = await setup(`/c/${CONVERSATION.id}`)
    queryClient.setQueryData<UiConversation>(queryKeys.conversations.detail(CONVERSATION.id), {
      ...CONVERSATION,
      messages: [],
    })
    await send.mutateAsync({ text: 'and now?', conversationId: CONVERSATION.id })

    expect(router.currentRoute.value.path).toBe(`/c/${CONVERSATION.id}`)
    const stored = queryClient.getQueryData<UiConversation>(
      queryKeys.conversations.detail(CONVERSATION.id),
    )
    expect(messagesIn(stored)).toEqual([
      ['user', 'and now?', 'done'],
      ['assistant', REPLY, 'done'],
    ])
  })

  it('marks the reply as failed on an error event, and the failed turn can be discarded', async () => {
    server.use(
      http.post('/api/chat', () =>
        sseResponse([
          sse('start', { conversation_id: NEW_CONVERSATION_ID, model: 'claude-sonnet-5' }),
          sse('error', { message: 'provider down' }),
        ]),
      ),
    )
    const { send, discard, queryClient } = await setup('/')
    await expect(send.mutateAsync({ text: 'hi', conversationId: null })).rejects.toThrow(
      'provider down',
    )
    const key = queryKeys.conversations.detail(NEW_CONVERSATION_ID)
    const stored = queryClient.getQueryData<UiConversation>(key)
    expect(stored?.messages.at(-1)).toMatchObject({ status: 'error', error: 'provider down' })

    const replyId = stored?.messages.at(-1)?.id ?? ''
    expect(discard(NEW_CONVERSATION_ID, replyId)).toMatchObject({ content: 'hi' })
    expect(queryClient.getQueryData<UiConversation>(key)?.messages).toEqual([])
  })
})
