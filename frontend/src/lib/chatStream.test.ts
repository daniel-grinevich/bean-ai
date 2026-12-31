import { http } from 'msw'
import { describe, expect, it } from 'vitest'
import type { ChatRequest } from '@/schemas/chat'
import { NEW_CONVERSATION_ID } from '@/test/fixtures'
import { sse, sseResponse } from '@/test/handlers'
import { server } from '@/test/setup'
import { ApiError } from './apiError'
import { streamChat } from './chatStream'

const request: ChatRequest = {
  message: 'hi',
  conversation_id: null,
  model: null,
  agent: null,
  attachment_ids: [],
}

async function collect(gen: AsyncGenerator<unknown>) {
  const out: unknown[] = []
  for await (const ev of gen) out.push(ev)
  return out
}

const respondWith = (frames: string[]) =>
  server.use(http.post('/api/chat', () => sseResponse(frames)))

describe('streamChat', () => {
  it('yields the parsed server-sent events in order', async () => {
    await expect(collect(streamChat(request))).resolves.toEqual([
      { event: 'start', data: { conversation_id: NEW_CONVERSATION_ID, model: 'claude-sonnet-5' } },
      { event: 'delta', data: { text: 'Hello ' } },
      { event: 'delta', data: { text: 'from the mock.' } },
      { event: 'done', data: {} },
    ])
  })

  it('handles CRLF line endings and comment lines', async () => {
    respondWith([': keep-alive\r\n\r\n', sse('delta', { text: 'a' }).replaceAll('\n', '\r\n')])
    await expect(collect(streamChat(request))).resolves.toEqual([
      { event: 'delta', data: { text: 'a' } },
    ])
  })

  it('skips events it does not know', async () => {
    respondWith([sse('tool_call', { name: 'x' }), sse('delta', { text: 'a' })])
    await expect(collect(streamChat(request))).resolves.toEqual([
      { event: 'delta', data: { text: 'a' } },
    ])
  })

  it('rejects a known event with the wrong shape', async () => {
    respondWith([sse('delta', { content: 'a' })])
    await expect(collect(streamChat(request))).rejects.toBeInstanceOf(ApiError)
  })

  it('rejects data that is not JSON', async () => {
    respondWith(['event: delta\ndata: {oops\n\n'])
    await expect(collect(streamChat(request))).rejects.toThrow("malformed 'delta' event")
  })
})
