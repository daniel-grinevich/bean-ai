// Mirrors backend/src/bean_ai_backend/conversations/schemas.py. Responses are parsed with these at
// the API boundary (lib/apiClient.ts); the TS types are inferred from them.
import * as z from 'zod/mini'
import { attachment } from './attachment'

// Backend datetimes: ISO 8601, with an offset when the value is timezone-aware.
export const timestamp = z.iso.datetime({ offset: true, local: true })

export const role = z.enum(['user', 'assistant'])
export type Role = z.infer<typeof role>

export const chatMessage = z.object({
  role,
  content: z.string(),
  // Model id that answered (assistant messages from the server).
  model: z.optional(z.nullable(z.string())),
  // Files sent with it (user messages only).
  attachments: z.optional(z.array(attachment)),
})
export type ChatMessage = z.infer<typeof chatMessage>

export const conversationSummary = z.object({
  id: z.uuid(),
  title: z.string(),
  updated_at: timestamp,
  message_count: z.int().check(z.nonnegative()),
})
export type ConversationSummary = z.infer<typeof conversationSummary>

export const conversationSummaries = z.array(conversationSummary)

export const conversation = z.object({
  id: z.uuid(),
  title: z.string(),
  updated_at: timestamp,
  messages: z.array(chatMessage),
})
export type Conversation = z.infer<typeof conversation>
