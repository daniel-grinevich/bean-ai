// Mirrors backend/src/bean_ai_backend/schemas/gpu_lock.py.
import * as z from 'zod/mini'

export const gpuLock = z.object({
  online: z.boolean(),
  model_id: z.nullable(z.string()),
  // Null: free, so anyone can take it.
  holder: z.nullable(z.object({ name: z.string(), is_you: z.boolean() })),
  seconds_left: z.nullable(z.number()),
  // Set while a model loads. Its seconds_left is an estimate; 0 means it takes longer than usual.
  switching: z.nullable(z.object({ model_id: z.string(), seconds_left: z.number() })),
  // The models the GPUs can switch to. Empty: switching isn't set up, or vLLM is down.
  switchable: z.array(z.string()),
})
export type GpuLock = z.infer<typeof gpuLock>
