// Mirrors backend/src/bean_ai_backend/schemas/attachments.py.
import * as z from 'zod/mini'

// The backend enforces both (services/artifacts/constants.py, schemas/chat.py).
export const ATTACHMENT_MAX_BYTES = 20 * 1024 * 1024
export const ATTACHMENTS_MAX = 10

export const attachment = z.object({
  id: z.uuid(),
  filename: z.string(),
  content_type: z.string(),
  size: z.int().check(z.nonnegative()),
})
export type Attachment = z.infer<typeof attachment>
