// Mirrors backend/src/bean_ai_backend/schemas/models.py (Provider is agent/registry.py's Literal).
import * as z from 'zod/mini'

export const modelProvider = z.enum(['anthropic', 'openrouter'])

export const modelInfo = z.object({
  id: z.string(),
  label: z.string(),
  provider: modelProvider,
  // False when the server has no API key for the provider.
  available: z.boolean(),
})
export type ModelInfo = z.infer<typeof modelInfo>

export const modelList = z.object({
  default: z.string(),
  models: z.array(modelInfo),
})
export type ModelList = z.infer<typeof modelList>
