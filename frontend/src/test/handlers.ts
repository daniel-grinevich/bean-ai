// MSW handlers for the bean API, backed by in-memory state that resetApi() restores between tests.
import { delay, http, HttpResponse } from 'msw'
import { AGENTS, CONVERSATION, HEALTH, MODELS, NEW_CONVERSATION_ID, REPLY } from './fixtures'

interface StoredConversation {
  id: string
  title: string
  updated_at: string
  messages: { role: 'user' | 'assistant'; content: string; model?: string | null }[]
}

let conversations = new Map<string, StoredConversation>()

export function resetApi() {
  conversations = new Map([[CONVERSATION.id, structuredClone(CONVERSATION) as StoredConversation]])
}
resetApi()

const summary = (c: StoredConversation) => ({
  id: c.id,
  title: c.title,
  updated_at: c.updated_at,
  message_count: c.messages.length,
})

// One SSE frame, as the backend writes it.
export const sse = (event: string, data: unknown) =>
  `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`

export function sseResponse(frames: string[]) {
  const encoder = new TextEncoder()
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame))
      controller.close()
    },
  })
  return new HttpResponse(stream, { headers: { 'Content-Type': 'text/event-stream' } })
}

const notFound = () => HttpResponse.json({ detail: 'Conversation not found' }, { status: 404 })

export const handlers = [
  http.get('/api/health', () => HttpResponse.json(HEALTH)),
  http.get('/api/models', () => HttpResponse.json(MODELS)),
  http.get('/api/agents', () => HttpResponse.json(AGENTS)),
  http.get('/api/conversations', () =>
    HttpResponse.json(
      [...conversations.values()]
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        .map(summary),
    ),
  ),
  http.get('/api/conversations/:id', ({ params }) => {
    const c = conversations.get(String(params.id))
    return c ? HttpResponse.json(c) : notFound()
  }),
  http.delete('/api/conversations/:id', ({ params }) =>
    conversations.delete(String(params.id)) ? new HttpResponse(null, { status: 204 }) : notFound(),
  ),
  http.post('/api/chat', async ({ request }) => {
    const body = (await request.json()) as { message?: string; conversation_id?: string | null }
    if (!body.message?.trim())
      return HttpResponse.json({ detail: 'message is required' }, { status: 422 })
    let c = body.conversation_id ? conversations.get(body.conversation_id) : undefined
    if (body.conversation_id && !c) return notFound()
    if (!c) {
      c = { id: NEW_CONVERSATION_ID, title: body.message, updated_at: '', messages: [] }
      conversations.set(c.id, c)
    }
    c.messages.push({ role: 'user', content: body.message }, { role: 'assistant', content: REPLY })
    c.updated_at = new Date().toISOString()
    await delay(10)
    return sseResponse([
      sse('start', { conversation_id: c.id, model: MODELS.default }),
      sse('delta', { text: REPLY.slice(0, 6) }),
      sse('delta', { text: REPLY.slice(6) }),
      sse('done', {}),
    ])
  }),
]
