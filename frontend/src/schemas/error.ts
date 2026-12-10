// Error bodies from FastAPI: {"detail": "..."}, or for validation errors (422) a list of issues.
import * as z from 'zod/mini'

export const apiErrorBody = z.looseObject({
  detail: z.union([z.string(), z.array(z.looseObject({ msg: z.string() }))]),
})
