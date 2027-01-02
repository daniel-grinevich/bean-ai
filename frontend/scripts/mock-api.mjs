// A stand-in for the FastAPI backend that speaks the same API (SSE chat, conversations, models,
// agents).
// Lets you work on the UI without a model key: `npm run mock`, then `VITE_API_TARGET=http://localhost:8010 npm run dev`.
import { randomUUID } from 'node:crypto'
import { createServer } from 'node:http'

const PORT = Number(process.env.MOCK_PORT ?? 8010)
const conversations = new Map()

const REPLIES = {
  offline: `Three machines are offline right now:

| Machine | Location | Offline since | Last error |
| --- | --- | --- | --- |
| NV-0142 | HQ Lobby | 2h 14m | Water pressure low |
| NV-0217 | Warehouse B | 47m | Lost network |
| NV-0031 | Riverside Café | 5h 02m | Grinder jam |

NV-0031 has been down longest. To pull the same list yourself:

\`\`\`sql
select machine_id, location, offline_since, last_error
from fleet.machine_status
where state = 'offline'
order by offline_since;
\`\`\``,
  default: `**HQ Lobby** had a solid week: **1,284 cups**, up 9% on last week.

| Day | Cups | Revenue | Top drink |
| --- | --- | --- | --- |
| Mon | 212 | $741.20 | Flat white |
| Tue | 198 | $689.50 | Latte |
| Wed | 231 | $802.75 | Flat white |
| Thu | 187 | $650.10 | Cappuccino |
| Fri | 256 | $889.40 | Latte |
| Sat | 104 | $361.00 | Espresso |
| Sun | 96 | $334.80 | Latte |

Friday peaked around 8:30am. Here's how you could chart it from crumb:

\`\`\`python
import pandas as pd

df = crumb.query("select day, cups from sales.daily where location = 'HQ Lobby'")
df.plot(x="day", y="cups", kind="bar", title="HQ Lobby: cups per day")
\`\`\`

The machine also reported two low-milk alerts, both cleared within 15 minutes.`,
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const json = (res, status, body) => {
  res.writeHead(status, { 'Content-Type': 'application/json' })
  res.end(body === undefined ? '' : JSON.stringify(body))
}
const summary = (c) => ({
  id: c.id,
  title: c.title,
  updated_at: c.updated_at,
  message_count: c.messages.length,
})

async function readBody(req) {
  let raw = ''
  for await (const chunk of req) raw += chunk
  return JSON.parse(raw || '{}')
}

const MODELS = {
  default: 'claude-sonnet-5',
  models: [
    { id: 'claude-sonnet-5', label: 'Claude Sonnet 5', provider: 'anthropic', available: true },
    { id: 'claude-opus-5-5', label: 'Claude Opus 5.5', provider: 'anthropic', available: true },
    {
      id: 'deepseek/deepseek-v4.1-flash-1017',
      label: 'DeepSeek',
      provider: 'openrouter',
      available: true,
    },
    { id: 'z-ai/glm-5.3', label: 'GLM 5.3', provider: 'openrouter', available: false },
  ],
}

const AGENTS = {
  default: 'bean',
  agents: [
    { id: 'bean', description: 'Ops assistant for the coffee-machine fleet' },
    { id: 'senior-dev-daniel', description: 'Builds and changes apps on the app platform (mock)' },
  ],
}

let lockedUntil = 0

// The GPUs: one local model at a time; switching takes a while (MOCK_SWITCH_MS).
const SWITCH_MS = Number(process.env.MOCK_SWITCH_MS ?? 70_000)
const LOCAL = [
  { id: 'qwen3-14b-abliterated', label: 'Qwen3 14B uncensored', provider: 'vllm' },
  { id: 'qwen3-coder-30b', label: 'Qwen3 Coder 30B', provider: 'vllm' },
]
let running = LOCAL[0].id
let loading = null

function gpuLock() {
  if (loading && Date.now() >= loading.until) {
    running = loading.id
    loading = null
  }
  const left = Math.floor((lockedUntil - Date.now()) / 1000)
  return {
    online: !loading,
    model_id: loading ? null : running,
    holder: left > 0 ? { name: 'dev@localhost', is_you: true } : null,
    seconds_left: left > 0 ? left : null,
    switching: loading && {
      model_id: loading.id,
      seconds_left: Math.max(0, Math.round((loading.until - Date.now()) / 1000)),
    },
    switchable: LOCAL.map((m) => m.id),
  }
}

function modelList() {
  const { model_id } = gpuLock()
  const local = LOCAL.map((m) => ({ ...m, available: m.id === model_id }))
  return { ...MODELS, models: [...MODELS.models, ...local] }
}

createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`)
  const match = url.pathname.match(/^\/api\/conversations\/([^/]+)$/)

  if (req.method === 'GET' && url.pathname === '/api/health')
    return json(res, 200, { status: 'ok', model: 'mock (no LLM)' })
  if (req.method === 'GET' && url.pathname === '/api/me')
    return json(res, 200, { email: 'dev@localhost', forgejo_username: null, is_admin: false })
  if (req.method === 'GET' && url.pathname === '/api/models') return json(res, 200, modelList())
  if (url.pathname.startsWith('/api/gpu-lock')) {
    if (req.method === 'POST') lockedUntil = Date.now() + 30 * 60_000
    if (req.method === 'DELETE') lockedUntil = 0
    if (url.pathname.endsWith('/switch')) {
      loading = { id: (await readBody(req)).model_id, until: Date.now() + SWITCH_MS }
    }
    return json(res, 200, gpuLock())
  }
  if (req.method === 'GET' && url.pathname === '/api/gpu-stats')
    return json(res, 200, {
      cards: [0, 1].map((index) => ({
        index,
        name: 'NVIDIA GeForce RTX 3060',
        celsius: 46 + 20 * index,
        load: 0.4 + 0.5 * index,
        fan: 0.4 * index,
        memory_used_bytes: 10.5e9,
        memory_total_bytes: 12.9e9,
        watts: 16 + 120 * index,
        watts_limit: 170,
      })),
      tokens_per_second: 75,
    })
  if (req.method === 'GET' && url.pathname === '/api/agents') return json(res, 200, AGENTS)
  if (req.method === 'GET' && url.pathname === '/api/conversations') {
    return json(
      res,
      200,
      [...conversations.values()]
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        .map(summary),
    )
  }
  if (match && req.method === 'GET') {
    const c = conversations.get(match[1])
    return c ? json(res, 200, c) : json(res, 404, { detail: 'Conversation not found' })
  }
  if (match && req.method === 'DELETE') {
    return conversations.delete(match[1])
      ? json(res, 204)
      : json(res, 404, { detail: 'Conversation not found' })
  }
  if (req.method === 'GET' && url.pathname === '/api/memories')
    return json(res, 200, {
      user: [
        {
          id: randomUUID(),
          content: 'The user is vegan.',
          ends_on: null,
          earlier: ['The user is vegetarian.', 'The user is vegan now.'].map((content) => ({
            content,
            reason: 'outdated',
            replaced_at: new Date().toISOString(),
          })),
        },
        { id: randomUUID(), content: 'The user is in Lisbon.', ends_on: '2099-01-08', earlier: [] },
      ],
      work: [{ id: randomUUID(), content: 'Tests in this project run with pytest.' }],
      declined: [],
      expired: [
        { id: randomUUID(), content: 'The user is in Porto.', ends_on: '2026-03-05', earlier: [] },
      ],
    })
  if (url.pathname.startsWith('/api/memories/')) return json(res, 204)
  if (req.method === 'POST' && url.pathname === '/api/chat') {
    const body = await readBody(req)
    const { message, conversation_id } = body
    // Like the backend: an omitted or null model means the default.
    const model = body.model ?? MODELS.default
    if (!message?.trim()) return json(res, 422, { detail: 'message is required' })
    if (!modelList().models.some((m) => m.id === model))
      return json(res, 422, { detail: `Unknown model '${model}'` })
    let c = conversation_id && conversations.get(conversation_id)
    if (conversation_id && !c) return json(res, 404, { detail: 'Conversation not found' })
    if (!c) {
      c = {
        // Same shape as the backend: a dashed UUID and an ISO timestamp from the start.
        id: randomUUID(),
        title: message.slice(0, 60),
        updated_at: new Date().toISOString(),
        messages: [],
      }
      conversations.set(c.id, c)
    }
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive',
    })
    const send = (event, data) => res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    let closed = false
    res.on('close', () => (closed = true))

    send('start', { conversation_id: c.id, model })
    if (/\berror\b/i.test(message)) {
      await sleep(400)
      send('error', { message: 'The model provider returned 503 (mock error).' })
      return res.end()
    }
    const reply = /offline/i.test(message) ? REPLIES.offline : REPLIES.default
    let text = ''
    for (const piece of reply.match(/[\s\S]{1,6}/g)) {
      if (closed) break
      text += piece
      send('delta', { text: piece })
      await sleep(18)
    }
    c.messages.push({ role: 'user', content: message }, { role: 'assistant', content: text, model })
    c.updated_at = new Date().toISOString()
    // Try it with "I'm vegetarian".
    if (/\bI'm\b/i.test(message))
      send('memory', {
        saved: [
          {
            id: randomUUID(),
            content: `The user said: ${message}`,
          },
        ],
        problem: null,
      })
    if (!closed) send('done', {})
    return res.end()
  }
  json(res, 404, { detail: 'Not found' })
}).listen(PORT, () => console.log(`mock bean API on http://localhost:${PORT}`))
