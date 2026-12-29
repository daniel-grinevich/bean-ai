<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import AppHeader from '@/components/AppHeader.vue'
import ChatComposer from '@/components/chat/ChatComposer.vue'
import EmptyState from '@/components/chat/EmptyState.vue'
import MessageList from '@/components/chat/MessageList.vue'
import { MessageSquareWarning } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from '@/components/ui/empty'
import AsyncState from '@/components/shared/AsyncState.vue'
import ConversationSkeleton from '@/components/shared/skeletons/ConversationSkeleton.vue'
import { useConversation } from '@/composables/useConversations'
import { useDiscardFailedTurn, useSendMessage } from '@/composables/useSendMessage'
import { ApiError } from '@/lib/apiError'
import { useChatStore } from '@/stores/chat'

const props = defineProps<{ conversationId?: string }>()

const chat = useChatStore()
const router = useRouter()
const id = computed(() => props.conversationId ?? null)

const conversation = useConversation(id)
const send = useSendMessage()
const discardFailedTurn = useDiscardFailedTurn()

const messages = computed(() => conversation.data.value?.messages ?? [])
const notFound = computed(
  () => conversation.error.value instanceof ApiError && conversation.error.value.status === 404,
)
const showEmpty = computed(() => !id.value && !messages.value.length)
const streamingHere = computed(() => chat.isStreaming && chat.streamingConversationId === id.value)

function onSend(text: string) {
  if (chat.isStreaming) return
  send.mutate({ text, conversationId: id.value })
}

function onRetry(replyId: string) {
  const text = discardFailedTurn(id.value, replyId)
  if (text) onSend(text)
}

// Screen readers get one announcement per reply rather than every streamed token.
const announcement = ref('')
watch(
  () => chat.isStreaming,
  (streaming) => {
    if (streaming) announcement.value = 'Bean is replying…'
    else {
      const last = messages.value.at(-1)
      if (last?.role !== 'assistant') return
      announcement.value =
        last.status === 'error'
          ? `Error: ${last.error ?? 'something went wrong'}`
          : last.status === 'stopped'
            ? 'Reply stopped.'
            : `Bean replied: ${last.content}`
    }
  },
)
</script>

<template>
  <AppHeader :title="conversation.data.value?.title" />

  <div class="sr-only" aria-live="polite" aria-atomic="true">{{ announcement }}</div>

  <EmptyState v-if="showEmpty" @pick="onSend" />

  <AsyncState
    v-else
    :data="conversation.data.value"
    :loading="conversation.isLoading.value"
    :error="conversation.error.value"
    :is-empty="() => false"
    @retry="conversation.refetch()"
  >
    <template #loading>
      <ConversationSkeleton class="mx-auto w-full max-w-3xl flex-1 px-4 py-6" />
    </template>
    <template #error="{ error, retry }">
      <Empty class="flex-1">
        <EmptyHeader>
          <EmptyMedia variant="icon"><MessageSquareWarning /></EmptyMedia>
          <EmptyTitle>
            {{ notFound ? 'Conversation not found' : "Couldn't load this conversation" }}
          </EmptyTitle>
          <EmptyDescription>
            {{
              notFound
                ? 'It may have been deleted, or the server restarted (history is kept in memory).'
                : error.message
            }}
          </EmptyDescription>
        </EmptyHeader>
        <EmptyContent class="flex-row justify-center">
          <Button v-if="!notFound" variant="outline" @click="retry">Try again</Button>
          <Button @click="router.push('/')">New chat</Button>
        </EmptyContent>
      </Empty>
    </template>
    <template #default="{ data }">
      <MessageList
        :messages="data.messages"
        :streaming="streamingHere"
        :can-retry="!chat.isStreaming"
        @retry="onRetry"
      />
    </template>
  </AsyncState>

  <ChatComposer
    :draft-key="id ?? 'new'"
    :streaming="chat.isStreaming"
    :disabled="!!id && conversation.isError.value"
    @send="onSend"
    @stop="chat.stop()"
  />
</template>
