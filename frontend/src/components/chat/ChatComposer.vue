<script setup lang="ts">
import { ArrowUp, Paperclip, Square } from '@lucide/vue'
import { useForm } from '@tanstack/vue-form'
import { useHotkey } from '@tanstack/vue-hotkeys'
import { useDebouncer } from '@tanstack/vue-pacer'
import { computed, nextTick, ref, watch } from 'vue'
import * as z from 'zod/mini'
import { Button } from '@/components/ui/button'
import { Kbd } from '@/components/ui/kbd'
import { InputGroup, InputGroupAddon, InputGroupTextarea } from '@/components/ui/input-group'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import AttachmentChip from '@/components/chat/AttachmentChip.vue'
import AgentPicker from '@/components/chat/AgentPicker.vue'
import ModelNotice from '@/components/chat/ModelNotice.vue'
import ModelPicker from '@/components/chat/ModelPicker.vue'
import FileDrop from '@/components/shared/FileDrop.vue'
import LaunchOutline from '@/components/shared/LaunchOutline.vue'
import { useAttachments } from '@/composables/useAttachments'
import { useSelectedModelInfo } from '@/composables/useModels'
import { ATTACHMENTS_MAX, type Attachment } from '@/schemas/attachment'
import { MESSAGE_MAX_LENGTH as MAX_LENGTH } from '@/schemas/chat'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ draftKey: string; streaming: boolean; disabled?: boolean }>()
const emit = defineEmits<{ send: [text: string, attachments: Attachment[]]; stop: [] }>()

const ui = useUiStore()
const attachments = useAttachments()
const model = useSelectedModelInfo()
// You can keep typing while the model isn't running; ModelNotice says why it won't send.
const modelReady = computed(() => model.value?.available ?? true)
const picker = ref<HTMLInputElement | null>(null)
const textarea = ref<InstanceType<typeof InputGroupTextarea> | null>(null)
const el = computed(() => {
  const node: unknown = textarea.value?.$el
  return node instanceof HTMLTextAreaElement ? node : null
})

const tooLong = z
  .string()
  .check(z.maxLength(MAX_LENGTH, `Keep it under ${MAX_LENGTH.toLocaleString()} characters`))
const messageSchema = tooLong.check(z.refine((v) => v.trim().length > 0, 'Type a message first'))

const form = useForm({
  defaultValues: { message: ui.getDraft(props.draftKey) },
  onSubmit: ({ value, formApi }) => {
    emit('send', value.message.trim(), attachments.take())
    formApi.reset({ message: '' })
    saveDraft.cancel()
    ui.setDraft(props.draftKey, '')
  },
})

const canSend = form.useStore(
  (s) => s.values.message.trim().length > 0 && s.values.message.length <= MAX_LENGTH,
)

// Persisting drafts on every keystroke would hammer localStorage; debounce it.
const saveDraft = useDebouncer((key: string, text: string) => ui.setDraft(key, text), { wait: 400 })

// Switching conversations swaps in that conversation's draft.
watch(
  () => props.draftKey,
  (key, oldKey) => {
    if (oldKey !== undefined) {
      saveDraft.flush()
      form.reset({ message: ui.getDraft(key) })
      attachments.clear()
    }
  },
)

function submit() {
  if (props.streaming || props.disabled || !modelReady.value || !attachments.ready.value) return
  void form.handleSubmit()
}

// Enter sends (or ⌘/Ctrl+Enter, if the user turned that off); Shift+Enter is a newline.
useHotkey(
  () => (ui.enterToSend ? 'Enter' : 'Mod+Enter'),
  (event) => {
    if (event.isComposing) return
    submit()
  },
  () => ({ target: el.value, ignoreInputs: false }),
)

function onPick(event: Event) {
  if (!(event.target instanceof HTMLInputElement)) return
  attachments.addFiles(event.target.files ?? [])
  event.target.value = '' // so picking the same file again still counts
  focus()
}

function onDrop(files: File[]) {
  attachments.addFiles(files)
  focus()
}

function onPaste(event: ClipboardEvent) {
  const files = event.clipboardData?.files
  if (!files?.length) return
  event.preventDefault()
  attachments.addFiles(files)
}

function focus() {
  el.value?.focus()
}
defineExpose({
  focus,
  setText: async (text: string) => {
    form.setFieldValue('message', text)
    await nextTick()
    focus()
  },
})
</script>

<template>
  <form class="relative mx-auto w-full max-w-[46rem] px-4 pb-6" novalidate @submit.prevent="submit">
    <FileDrop
      hint="Images, PDFs or text files, up to 20 MB each"
      :blocked="
        disabled
          ? 'No files here'
          : attachments.full.value
            ? `${ATTACHMENTS_MAX} files is the limit`
            : undefined
      "
      @files="onDrop"
    />
    <form.Field name="message" :validators="{ onSubmit: messageSchema, onChange: tooLong }">
      <template #default="{ field }">
        <label for="composer" class="sr-only">Message Bean</label>
        <div class="group/launch relative">
          <!-- Only on a new chat; in a chat the box stays quiet. -->
          <LaunchOutline v-if="draftKey === 'new'" />
          <InputGroup
            class="relative rounded-2xl bg-card shadow-sm has-disabled:bg-card has-disabled:opacity-100 has-[[data-slot=input-group-control]:focus-visible]:border-primary has-[[data-slot=input-group-control]:focus-visible]:ring-0 dark:bg-card dark:has-disabled:bg-card"
          >
            <ModelNotice />
            <ul v-if="attachments.items.value.length" class="flex w-full flex-wrap gap-2 px-4 pt-4">
              <li v-for="item in attachments.items.value" :key="item.key" class="max-w-full">
                <AttachmentChip
                  :name="item.name"
                  :loading="!item.uploaded && !item.error"
                  :error="item.error"
                  removable
                  @remove="attachments.remove(item.key)"
                />
              </li>
            </ul>
            <InputGroupTextarea
              id="composer"
              ref="textarea"
              :model-value="field.state.value"
              :disabled="disabled"
              :aria-invalid="field.state.meta.errors.length > 0 || undefined"
              aria-describedby="composer-hint composer-error"
              placeholder="Ask Bean about your machines…"
              rows="1"
              class="max-h-60 min-h-14 w-full px-4 pt-4 pb-2 text-base md:text-base"
              @update:model-value="
                (v: string | number) => {
                  field.handleChange(String(v))
                  saveDraft.maybeExecute(draftKey, String(v))
                }
              "
              @blur="field.handleBlur"
              @paste="onPaste"
            />
            <InputGroupAddon align="block-end" class="gap-1 px-2.5 pb-2.5">
              <input ref="picker" type="file" multiple class="hidden" @change="onPick" />
              <Tooltip>
                <TooltipTrigger as-child>
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    aria-label="Attach files"
                    :disabled="disabled || attachments.full.value"
                    @click="picker?.click()"
                  >
                    <Paperclip />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Attach images, PDFs or text files</TooltipContent>
              </Tooltip>
              <AgentPicker class="shrink-0" />
              <ModelPicker />
              <p id="composer-hint" class="ml-auto hidden px-2 text-xs font-normal lg:block">
                {{ ui.enterToSend ? 'Shift + Enter for a new line' : '⌘ + Enter to send' }}
              </p>
              <Tooltip v-if="streaming">
                <TooltipTrigger as-child>
                  <Button
                    type="button"
                    size="icon"
                    class="ml-auto lg:ml-0"
                    aria-label="Stop generating"
                    @click="emit('stop')"
                  >
                    <Square class="fill-current" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Stop <Kbd class="ml-1">Esc</Kbd></TooltipContent>
              </Tooltip>
              <Tooltip v-else>
                <TooltipTrigger as-child>
                  <Button
                    type="submit"
                    size="icon"
                    class="ml-auto disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100 lg:ml-0"
                    aria-label="Send message"
                    :disabled="!canSend || disabled || !modelReady || !attachments.ready.value"
                  >
                    <ArrowUp />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>
                  Send <Kbd class="ml-1">{{ ui.enterToSend ? '↵' : '⌘↵' }}</Kbd>
                </TooltipContent>
              </Tooltip>
            </InputGroupAddon>
          </InputGroup>
        </div>
        <div class="mt-2 flex min-h-4 justify-between gap-4 px-4 text-xs text-muted-foreground">
          <p id="composer-error" class="text-destructive" aria-live="polite">
            {{
              field.state.meta.errors
                .map((e) => (typeof e === 'string' ? e : e?.message))
                .join(', ')
            }}
          </p>
        </div>
      </template>
    </form.Field>
  </form>
</template>
