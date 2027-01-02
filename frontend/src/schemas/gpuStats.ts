// Mirrors backend/src/bean_ai_backend/schemas/gpu_stats.py.
import * as z from 'zod/mini'

const reading = z.nullable(z.number())

export const gpuCard = z.object({
  index: z.number(),
  name: z.string(),
  celsius: reading,
  // 0 to 1.
  load: reading,
  fan: reading,
  memory_used_bytes: reading,
  memory_total_bytes: reading,
  watts: reading,
  watts_limit: reading,
})
export type GpuCard = z.infer<typeof gpuCard>

export const gpuStats = z.object({
  cards: z.array(gpuCard),
  // How fast the latest replies were written. Null: none in the last few hours.
  tokens_per_second: reading,
})
export type GpuStats = z.infer<typeof gpuStats>
