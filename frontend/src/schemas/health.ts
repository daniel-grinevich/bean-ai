// GET /api/health (backend/src/bean_ai_backend/routers/health.py returns a plain dict).
import * as z from 'zod/mini'

export const health = z.object({
  status: z.string(),
  model: z.optional(z.string()),
})
export type Health = z.infer<typeof health>
