// Mirrors Me in backend/src/bean_ai_backend/schemas/users.py.
import * as z from 'zod/mini'

export const me = z.object({
  email: z.string(),
  forgejo_username: z.nullable(z.string()),
  is_admin: z.boolean(),
})
export type Me = z.infer<typeof me>
