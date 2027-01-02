// MSW handlers for the bean API, backed by in-memory state that resetApi() restores between tests.
import { delay, http, HttpResponse } from 'msw'
import { chatRequest } from '@/schemas/chat'
import type { Conversation, ConversationMatch } from '@/schemas/conversation'
import {
  AGENTS,
  CONVERSATION,
  GPU_LOCK,
  GPU_STATS,
  HEALTH,
  MODELS,
  NEW_CONVERSATION_ID,
  REPLY,
} from './fixtures'

type StoredConversation = Conversation

let conversations = new Map<string, StoredConversation>()

export function resetApi() {
  conversations = new Map([[CONVERSATION.id, structuredClone(CONVERSATION)]])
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
  http.get('/api/me', () => HttpResponse.json({ email: 'dev@localhost', forgejo_username: null })),
  http.get('/api/models', () => HttpResponse.json(MODELS)),
  http.get('/api/gpu-lock', () => HttpResponse.json(GPU_LOCK)),
  http.post('/api/gpu-lock', () =>
    HttpResponse.json({
      ...GPU_LOCK,
      holder: { name: 'dev@localhost', is_you: true },
      seconds_left: 1800,
    }),
  ),
  http.delete('/api/gpu-lock', () => HttpResponse.json(GPU_LOCK)),
  http.get('/api/gpu-stats', () => HttpResponse.json(GPU_STATS)),
  http.get('/api/agents', () => HttpResponse.json(AGENTS)),
  http.get('/api/conversations', () =>
    HttpResponse.json(
      [...conversations.values()]
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        .map(summary),
    ),
  ),
  http.post('/api/conversations/search', async ({ request }) => {
    const { query } = (await request.json()) as { query: string }
    const has = (text: string) => text.toLowerCase().includes(query.toLowerCase())
    return HttpResponse.json(
      [...conversations.values()].flatMap((c): ConversationMatch[] => {
        const position = c.messages.findLastIndex((m) => has(m.content))
        if (position < 0 && !has(c.title)) return []
        const { id, title, updated_at } = c
        return position < 0
          ? [{ id, title, updated_at, position: null, snippet: null }]
          : [{ id, title, updated_at, position, snippet: c.messages[position]!.content }]
      }),
    )
  }),
  http.get('/api/conversations/:id', ({ params }) => {
    const c = conversations.get(String(params.id))
    return c ? HttpResponse.json(c) : notFound()
  }),
  http.delete('/api/conversations/:id', ({ params }) =>
    conversations.delete(String(params.id)) ? new HttpResponse(null, { status: 204 }) : notFound(),
  ),
  http.post('/api/attachments', async ({ request }) => {
    const file = (await request.formData()).get('file')
    if (!(file instanceof File)) return HttpResponse.json({ detail: 'no file' }, { status: 422 })
    if (file.name === 'bad.zip')
      return HttpResponse.json(
        { detail: 'Bean can open images, PDFs and text files.' },
        { status: 415 },
      )
    return HttpResponse.json(
      { id: crypto.randomUUID(), filename: file.name, content_type: 'text/plain', size: file.size },
      { status: 201 },
    )
  }),
  http.post('/api/chat', async ({ request }) => {
    // Parsing with the client's own request schema checks what the app sends.
    const body = chatRequest.parse(await request.json())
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
