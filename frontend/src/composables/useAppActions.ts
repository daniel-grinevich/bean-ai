import { useQueryClient } from '@tanstack/vue-query'
import { nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useMediaQuery } from '@vueuse/core'
import { conversationKey } from '@/lib/queryKeys'
import { useChatStore } from '@/stores/chat'
import { useUiStore } from '@/stores/ui'

export function focusComposer() {
  document.getElementById('composer')?.focus()
}

export function useAppActions() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const chat = useChatStore()
  const ui = useUiStore()
  const isDesktop = useMediaQuery('(min-width: 768px)')

  async function newChat() {
    ui.mobileSidebarOpen = false
    // Clear an unsent new chat's leftovers (a failed first turn), unless a reply is still streaming.
    if (!chat.isStreaming) await queryClient.resetQueries({ queryKey: conversationKey(null) })
    await router.push('/')
    await nextTick()
    focusComposer()
  }

  function toggleSidebar() {
    if (isDesktop.value) ui.sidebarOpen = !ui.sidebarOpen
    else ui.mobileSidebarOpen = !ui.mobileSidebarOpen
  }

  return { newChat, toggleSidebar, isDesktop }
}
