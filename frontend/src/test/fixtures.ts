// Canned API data for tests, typed by the API schemas so they can't drift from them.
import type { AgentList } from '@/schemas/agent'
import type { Conversation } from '@/schemas/conversation'
import type { GpuLock } from '@/schemas/gpuLock'
import type { GpuStats } from '@/schemas/gpuStats'
import type { Health } from '@/schemas/health'
import type { Me } from '@/schemas/me'
import type { ModelList } from '@/schemas/model'

export const MODELS: ModelList = {
  default: 'claude-sonnet-5',
  models: [
    { id: 'claude-sonnet-5', label: 'Claude Sonnet 5', provider: 'anthropic', available: true },
    { id: 'claude-opus-5-5', label: 'Claude Opus 5.5', provider: 'anthropic', available: true },
    { id: 'z-ai/glm-5.3', label: 'GLM 5.3', provider: 'openrouter', available: false },
  ],
}

export const AGENTS: AgentList = {
  default: 'bean',
  agents: [
    { id: 'bean', description: 'Ops assistant for the coffee-machine fleet' },
    { id: 'senior-dev-daniel', description: 'Builds and changes apps on the app platform' },
  ],
}

export const GPU_LOCK: GpuLock = {
  online: true,
  model_id: 'qwen3-14b-abliterated',
  holder: null,
  seconds_left: null,
  switching: null,
  switchable: [],
}

export const GPU_STATS: GpuStats = {
  cards: [
    {
      index: 0,
      name: 'NVIDIA GeForce RTX 3060',
      celsius: 84,
      load: 0.97,
      fan: 0.7,
      memory_used_bytes: 10.5 * 1024 ** 3,
      memory_total_bytes: 12 * 1024 ** 3,
      watts: 158,
      watts_limit: 170,
    },
  ],
  tokens_per_second: 74.6,
}

export const ME: Me = { email: 'dev@localhost', forgejo_username: null, is_admin: false }

export const HEALTH: Health = { status: 'ok', model: 'claude-sonnet-5' }

export const CONVERSATION: Conversation = {
  id: '0b7d5c1e-3f7a-4c2b-9a51-1d2e3f4a5b6c',
  title: 'Which machines are offline?',
  updated_at: '2026-12-09T09:30:00Z',
  messages: [
    { role: 'user', content: 'Which machines are offline?' },
    { role: 'assistant', content: 'Three machines are offline.', model: 'claude-sonnet-5' },
  ],
}

export const NEW_CONVERSATION_ID = '7f3e2d1c-0b9a-4876-a543-210fedcba987'
export const REPLY = 'Hello from the mock.'
