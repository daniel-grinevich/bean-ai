// Canned API data for tests, shaped like the backend's responses (ids are UUIDs, times ISO 8601).

export const MODELS = {
  default: 'claude-sonnet-5',
  models: [
    { id: 'claude-sonnet-5', label: 'Claude Sonnet 5', provider: 'anthropic', available: true },
    { id: 'claude-opus-5-5', label: 'Claude Opus 5.5', provider: 'anthropic', available: true },
    { id: 'z-ai/glm-5.3', label: 'GLM 5.3', provider: 'openrouter', available: false },
  ],
}

export const AGENTS = {
  default: 'bean',
  agents: [
    { id: 'bean', description: 'Ops assistant for the coffee-machine fleet' },
    { id: 'senior-dev-daniel', description: 'Builds and changes apps on the app platform' },
  ],
}

export const HEALTH = { status: 'ok', model: 'claude-sonnet-5' }

export const CONVERSATION = {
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
