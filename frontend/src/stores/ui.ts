import { useLocalStorage } from '@vueuse/core'
import { defineStore } from 'pinia'
import { ref } from 'vue'
import * as z from 'zod/mini'

export const themePreference = z.enum(['system', 'light', 'dark'])
export type ThemePreference = z.infer<typeof themePreference>

// A theme from untrusted input (localStorage, a component event), or null if it isn't one.
export function parseTheme(value: unknown): ThemePreference | null {
  const parsed = z.safeParse(themePreference, value)
  return parsed.success ? parsed.data : null
}

// Client-only UI state. Server data (conversations, messages) lives in TanStack Query.
export const useUiStore = defineStore('ui', () => {
  const sidebarOpen = useLocalStorage('bean:sidebar-open', true)
  const mobileSidebarOpen = ref(false)
  const theme = useLocalStorage<ThemePreference>('bean:theme', 'system', {
    // A stored value that isn't a theme (edited by hand, an old version) falls back to the default.
    serializer: { read: (raw) => parseTheme(raw) ?? 'system', write: (value) => value },
  })
  const enterToSend = useLocalStorage('bean:enter-to-send', true)
  // Chosen model id; null means the server default.
  const model = useLocalStorage<string | null>('bean:model', null)
  // Chosen agent id; null means the server default.
  const agent = useLocalStorage<string | null>('bean:agent', null)
  const settingsOpen = ref(false)

  // Unsent composer text per conversation ("new" for a chat that has no id yet).
  const drafts = useLocalStorage<Record<string, string>>('bean:drafts', {})
  function getDraft(key: string) {
    return drafts.value[key] ?? ''
  }
  function setDraft(key: string, text: string) {
    if (text) drafts.value = { ...drafts.value, [key]: text }
    else if (key in drafts.value) {
      const { [key]: _removed, ...rest } = drafts.value
      drafts.value = rest
    }
  }

  return {
    sidebarOpen,
    mobileSidebarOpen,
    theme,
    enterToSend,
    model,
    agent,
    settingsOpen,
    getDraft,
    setDraft,
  }
})
