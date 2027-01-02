<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppHeader from '@/components/AppHeader.vue'
import ChatComposer from '@/components/chat/ChatComposer.vue'
import ChatGreeting from '@/components/chat/ChatGreeting.vue'
import ExamplePrompts from '@/components/chat/ExamplePrompts.vue'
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
import BeanLoader from '@/components/shared/BeanLoader.vue'
import DuneRidge from '@/components/sky/DuneRidge.vue'
import StarField from '@/components/sky/StarField.vue'
import { useSelectedAgent } from '@/composables/useAgents'
import { useConversation } from '@/composables/useConversations'
import { useSelectedModelInfo } from '@/composables/useModels'
import { useDiscardFailedTurn, useSendMessage } from '@/composables/useSendMessage'
import { useViewTransition } from '@/composables/useViewTransition'
import { ApiError } from '@/lib/apiError'
import { EXAMPLE_PROMPTS } from '@/lib/examplePrompts'
import { positionInHash } from '@/router'
import type { Attachment } from '@/schemas/attachment'
import { useChatStore } from '@/stores/chat'

const props = defineProps<{ conversationId?: string }>()

const chat = useChatStore()
const router = useRouter()
const route = useRoute()
const id = computed(() => props.conversationId ?? null)

const conversation = useConversation(id)
const send = useSendMessage()
const agent = useSelectedAgent()
const model = useSelectedModelInfo()
const discardFailedTurn = useDiscardFailedTurn()

const messages = computed(() => conversation.data.value?.messages ?? [])
const notFound = computed(
  () => conversation.error.value instanceof ApiError && conversation.error.value.status === 404,
)
const isNew = computed(() => !id.value && !messages.value.length)
const showEmpty = useViewTransition(isNew)
const streamingHere = computed(() => chat.isStreaming && chat.streamingConversationId === id.value)

function onSend(text: string, attachments: Attachment[] = []) {
  // The message box says why (ModelNotice); this stops the example questions and Retry too.
  if (chat.isStreaming || model.value?.available === false) return
  send.mutate({ text, conversationId: id.value, attachments })
}

function onRetry(replyId: string) {
  const failed = discardFailedTurn(id.value, replyId)
  if (failed) onSend(failed.content, failed.attachments)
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
  <div class="relative flex min-h-0 flex-1 flex-col overflow-x-clip">
    <StarField :quiet-width="800" />
    <!-- Lower and fainter in a chat, where it stays behind the message box. -->
    <DuneRidge
      class="absolute inset-x-0 bottom-0 w-full"
      :class="showEmpty ? 'h-20 text-foreground/35 sm:h-40' : 'h-24 text-foreground/20'"
    />
    <AppHeader :title="conversation.data.value?.title" />

    <div class="sr-only" aria-live="polite" aria-atomic="true">{{ announcement }}</div>

    <!-- A new chat is one column in the middle of the screen: the sign, the message box, the
         prompts. The margin is the room the box's outlines need. -->
    <ChatGreeting
      v-if="showEmpty"
      class="relative mx-auto mt-auto mb-12 w-full max-w-[46rem] px-4 [view-transition-name:greeting]"
    />

    <AsyncState
      v-else
      :data="conversation.data.value"
      :loading="conversation.isLoading.value"
      :error="conversation.error.value"
      :is-empty="() => false"
      @retry="conversation.refetch()"
    >
      <template #loading>
        <BeanLoader
          class="flex-1 appear-late flex-col justify-center"
          :rows="19"
          label="Opening the conversation…"
        />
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
          class="[view-transition-name:thread]"
          :messages="data.messages"
          :jump-to="positionInHash(route.hash)"
          :streaming="streamingHere"
          :can-retry="!chat.isStreaming"
          @retry="onRetry"
        />
      </template>
    </AsyncState>

    <ChatComposer
      class="[view-transition-name:composer]"
      :draft-key="id ?? 'new'"
      :streaming="chat.isStreaming"
      :disabled="!!id && conversation.isError.value"
      @send="onSend"
      @stop="chat.stop()"
    />

    <!-- The bottom padding is as tall as the header, so the column is centred on the screen. -->
    <div
      v-if="showEmpty"
      class="relative mx-auto mb-auto w-full max-w-[46rem] px-4 pb-14 [view-transition-name:prompts]"
    >
      <ExamplePrompts
        class="[@media(max-height:560px)]:hidden"
        :prompts="EXAMPLE_PROMPTS[agent ?? 'bean'] ?? []"
        :disabled="model?.available === false"
        @pick="(text) => onSend(text)"
      />
    </div>
  </div>
</template>
