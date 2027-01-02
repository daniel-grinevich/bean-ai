// Mirrors backend/src/bean_ai_backend/schemas/memories.py.
import * as z from 'zod/mini'

// A fact bean remembered about you.
export const memoryNote = z.object({ id: z.uuid(), content: z.string() })
export type MemoryNote = z.infer<typeof memoryNote>

// Everything stored: about you, about your work, and the facts you took back.
export const memoryList = z.object({
  user: z.array(memoryNote),
  work: z.array(memoryNote),
  declined: z.array(memoryNote),
})
export type MemoryList = z.infer<typeof memoryList>
