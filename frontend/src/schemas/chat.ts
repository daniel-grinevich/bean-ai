// POST /api/chat: the request (backend/src/bean_ai_backend/chat/schemas.py) and the server-sent
// events in its response (backend/src/bean_ai_backend/chat/service.py).
import * as z from 'zod/mini'
import { ATTACHMENTS_MAX } from './attachment'
import { memoryNote } from './memory'

export const MESSAGE_MAX_LENGTH = 8000

export const chatRequest = z.object({
  message: z.string().check(z.minLength(1), z.maxLength(MESSAGE_MAX_LENGTH)),
  conversation_id: z.nullable(z.uuid()),
  model: z.nullable(z.string()),
  agent: z.nullable(z.string()),
  attachment_ids: z.array(z.uuid()).check(z.maxLength(ATTACHMENTS_MAX)),
})
export type ChatRequest = z.infer<typeof chatRequest>

export const streamEvent = z.discriminatedUnion('event', [
  z.object({
    event: z.literal('start'),
    data: z.object({ conversation_id: z.uuid(), model: z.string() }),
  }),
  z.object({ event: z.literal('delta'), data: z.object({ text: z.string() }) }),
  z.object({
    event: z.literal('memory'),
    data: z.object({ saved: z.array(memoryNote), problem: z.nullable(z.string()) }),
  }),
  z.object({ event: z.literal('done'), data: z.object({}) }),
  z.object({ event: z.literal('error'), data: z.object({ message: z.string() }) }),
])
export type StreamEvent = z.infer<typeof streamEvent>
export const STREAM_EVENTS: readonly string[] = ['start', 'delta', 'memory', 'done', 'error']
