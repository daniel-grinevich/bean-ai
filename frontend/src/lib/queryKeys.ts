// Every TanStack Query key in the app. Composables read and invalidate through these, never literals.
// Keys nest, so a prefix addresses a whole family: conversations.all matches every key below it.
export const queryKeys = {
  me: ['me'] as const,
  health: ['health'] as const,
  models: ['models'] as const,
  gpuLock: ['gpu-lock'] as const,
  gpuStats: ['gpu-stats'] as const,
  agents: ['agents'] as const,
  memories: ['memories'] as const,
  admin: {
    all: ['admin'] as const,
    people: () => ['admin', 'people'] as const,
    person: (id: string) => ['admin', 'people', id] as const,
    groups: () => ['admin', 'groups'] as const,
    connections: () => ['admin', 'connections'] as const,
    changes: () => ['admin', 'changes'] as const,
  },
  conversations: {
    all: ['conversations'] as const,
    list: () => ['conversations', 'list'] as const,
    details: () => ['conversations', 'detail'] as const,
    detail: (id: string) => ['conversations', 'detail', id] as const,
    search: (query: string) => ['conversations', 'search', query] as const,
    // A new chat's messages, from the first send until the server gives the conversation an id.
    draft: () => ['conversations', 'draft'] as const,
  },
}

// The cache entry that holds a conversation's messages: its detail, or the draft for a new chat.
export const conversationKey = (id: string | null) =>
  id ? queryKeys.conversations.detail(id) : queryKeys.conversations.draft()
