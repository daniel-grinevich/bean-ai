import type { Attachment } from '@/schemas/attachment'
import type { Role } from '@/schemas/conversation'
import type { MemoryNote } from '@/schemas/memory'

export type MessageStatus = 'done' | 'streaming' | 'stopped' | 'error'

// A message as the UI sees it: server messages plus client-only status for the live reply.
export interface UiMessage {
  id: string
  role: Role
  content: string
  status: MessageStatus
  error?: string
  attachments?: Attachment[]
  // What bean remembered with this reply.
  memories?: MemoryNote[]
  // Why it couldn't. Not stored, so it's gone after a reload.
  memoryProblem?: string | null
}

// A conversation as the UI sees it. id is null for the new-chat draft (see lib/queryKeys.ts).
export interface UiConversation {
  id: string | null
  title: string
  updated_at: string
  messages: UiMessage[]
}

export const newId = () => crypto.randomUUID()
