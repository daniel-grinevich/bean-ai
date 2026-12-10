import { http } from 'msw'
import { describe, expect, it } from 'vitest'
import { sse, sseResponse } from '@/test/handlers'
import { server } from '@/test/setup'
import { streamChat } from './chatStream'

async function collect(gen: AsyncGenerator<unknown>) {
  const out: unknown[] = []
  for await (const ev of gen) out.push(ev)
  return out
}

describe('streamChat', () => {
  it('yields the server-sent events in order', async () => {
    const events = await collect(streamChat('hi', null, null, null))
    expect(events).toEqual([
      { event: 'start', data: { conversation_id: expect.any(String), model: 'claude-sonnet-5' } },
      { event: 'delta', data: { text: 'Hello ' } },
      { event: 'delta', data: { text: 'from the mock.' } },
      { event: 'done', data: {} },
    ])
  })

  it('handles CRLF line endings and comment lines', async () => {
    server.use(
      http.post('/api/chat', () =>
        sseResponse([': keep-alive\r\n\r\n', sse('delta', { text: 'a' }).replaceAll('\n', '\r\n')]),
      ),
    )
    await expect(collect(streamChat('hi', null, null, null))).resolves.toEqual([
      { event: 'delta', data: { text: 'a' } },
    ])
  })
})
