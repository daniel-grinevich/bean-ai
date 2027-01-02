// Mirrors backend/src/bean_ai_backend/schemas/memories.py.
import * as z from 'zod/mini'

// A fact bean remembered about you.
export const memoryNote = z.object({
  id: z.uuid(),
  content: z.string(),
  // The last day it is true. Missing or null: it has no end.
  ends_on: z.nullish(z.iso.date()),
})
export type MemoryNote = z.infer<typeof memoryNote>

// What a fact said before Bean's nightly tidying replaced it.
export const earlierWording = z.object({
  content: z.string(),
  reason: z.enum(['same', 'outdated']),
  replaced_at: z.iso.datetime({ offset: true }),
})
export type EarlierWording = z.infer<typeof earlierWording>

// Newest change first. With earlier wordings, the last merge can be undone.
export const memoryFact = z.extend(memoryNote, { earlier: z.array(earlierWording) })
export type MemoryFact = z.infer<typeof memoryFact>

// Everything stored: about you, about your work, the facts you took back, and those that ended.
export const memoryList = z.object({
  user: z.array(memoryFact),
  work: z.array(memoryNote),
  declined: z.array(memoryFact),
  expired: z.array(memoryFact),
})
export type MemoryList = z.infer<typeof memoryList>
