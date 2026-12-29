import { useQueryClient } from '@tanstack/vue-query'
import { nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { conversationKey } from '@/lib/queryKeys'
import { useChatStore } from '@/stores/chat'

export function focusComposer() {
  document.getElementById('composer')?.focus()
}

export function useAppActions() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const chat = useChatStore()

  async function newChat() {
    // Clear an unsent new chat's leftovers (a failed first turn), unless a reply is still streaming.
    if (!chat.isStreaming) await queryClient.resetQueries({ queryKey: conversationKey(null) })
    await router.push('/')
    await nextTick()
    focusComposer()
  }

  return { newChat }
}
