import { apiFetch, parseResponse, toNetworkError } from '@/lib/apiClient'
import { ApiError } from '@/lib/apiError'
import { type ChatRequest, STREAM_EVENTS, type StreamEvent, streamEvent } from '@/schemas/chat'

const PATH = '/api/chat'

// POST a message and yield the server-sent events from the response body, each parsed with the
// streamEvent schema. Events this client doesn't know are skipped, so the backend can add new ones.
export async function* streamChat(
  request: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const res = await apiFetch(PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(request),
    signal,
  })
  if (!res.body) throw new ApiError('The server sent an empty response', res.status)

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  while (true) {
    let result: ReadableStreamReadResult<string>
    try {
      result = await reader.read()
    } catch (err) {
      throw toNetworkError(err)
    }
    const { value, done } = result
    if (done) break
    buffer += value.replace(/\r\n/g, '\n')
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const chunk = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const frame = parseFrame(chunk, res.status)
      if (!frame) continue
      if (!STREAM_EVENTS.includes(frame.event)) {
        console.warn(`Ignoring unknown chat event '${frame.event}'`)
        continue
      }
      yield parseResponse(streamEvent, frame, PATH, res.status)
    }
  }
}

// One SSE frame: its event name and its JSON data (null for a comment or keep-alive).
function parseFrame(chunk: string, status: number): { event: string; data: unknown } | null {
  let event = 'message'
  const data: string[] = []
  for (const line of chunk.split('\n')) {
    if (line.startsWith(':')) continue // SSE comment / keep-alive
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
  }
  if (!data.length) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(data.join('\n'))
  } catch (err) {
    throw new ApiError(`The server sent a malformed '${event}' event`, status, { cause: err })
  }
  return { event, data: parsed }
}
