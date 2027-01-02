<script setup lang="ts">
import { Copy, RotateCcw, TriangleAlert } from '@lucide/vue'
import { useClipboard } from '@vueuse/core'
import { toast } from 'vue-sonner'
import BeanMark from '@/components/BeanMark.vue'
import BeanLoader from '@/components/shared/BeanLoader.vue'
import { Alert, AlertAction, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { UiMessage } from '@/lib/types'
import AttachmentChip from './AttachmentChip.vue'
import MemoryNotes from './MemoryNotes.vue'
import MarkdownContent from './MarkdownContent.vue'

const props = defineProps<{ message: UiMessage; canRetry: boolean }>()
const emit = defineEmits<{ retry: [id: string] }>()

const { copy } = useClipboard({ legacy: true })
async function copyMessage() {
  await copy(props.message.content)
  toast.success('Copied to clipboard')
}
</script>

<template>
  <article
    v-if="message.role === 'user'"
    class="flex flex-col items-end gap-2"
    aria-label="You said"
  >
    <ul v-if="message.attachments?.length" class="flex max-w-[85%] flex-wrap justify-end gap-2">
      <li v-for="file in message.attachments" :key="file.id" class="max-w-full">
        <AttachmentChip :name="file.filename" :href="`/api/attachments/${file.id}`" />
      </li>
    </ul>
    <div
      class="max-w-[85%] rounded-xl bg-secondary px-4 py-2.5 whitespace-pre-wrap text-secondary-foreground sm:max-w-[75%]"
    >
      {{ message.content }}
    </div>
  </article>

  <article v-else class="group flex gap-3" aria-label="Bean said">
    <BeanMark
      v-if="message.content || message.status !== 'streaming'"
      class="mt-1 size-5 shrink-0 text-primary"
      :busy="message.status === 'streaming'"
    />
    <div class="min-w-0 flex-1">
      <BeanLoader
        v-if="message.status === 'streaming' && !message.content"
        label="Brewing…"
        class="-mt-1"
      />
      <MarkdownContent
        v-else-if="message.content"
        :text="message.content"
        :streaming="message.status === 'streaming'"
        :class="{ 'streaming-caret': message.status === 'streaming' }"
      />

      <Alert v-if="message.status === 'error'" variant="destructive" class="mt-2">
        <TriangleAlert aria-hidden="true" />
        <AlertDescription>{{ message.error || 'Something went wrong.' }}</AlertDescription>
        <AlertAction v-if="canRetry">
          <Button size="sm" variant="outline" @click="emit('retry', message.id)">
            <RotateCcw /> Retry
          </Button>
        </AlertAction>
      </Alert>

      <div
        v-if="message.status !== 'streaming' && message.content"
        class="mt-1 flex items-center gap-1"
      >
        <Badge v-if="message.status === 'stopped'" variant="secondary" class="mr-1">Stopped</Badge>
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              size="icon-xs"
              variant="ghost"
              aria-label="Copy message"
              class="transition-opacity sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100"
              @click="copyMessage"
            >
              <Copy />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Copy message</TooltipContent>
        </Tooltip>
      </div>

      <MemoryNotes class="mt-2" :message="message" />
    </div>
  </article>
</template>
