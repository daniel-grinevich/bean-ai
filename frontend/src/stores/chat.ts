import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'

// The reply being streamed, if any: which conversation it writes to (null while a new chat has no
// id yet) and how to stop it. Client-side coordination only: the messages live in the query cache.
export const useChatStore = defineStore('chat', () => {
  const streamingConversationId = ref<string | null>(null)
  const controller = shallowRef<AbortController | null>(null)
  const isStreaming = computed(() => controller.value !== null)

  function stop() {
    controller.value?.abort()
  }

  return { streamingConversationId, controller, isStreaming, stop }
})
