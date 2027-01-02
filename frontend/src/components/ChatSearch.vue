<script setup lang="ts">
// ⌘K: find a chat by its title or by anything said in it, or start a new one.
import { Search, SquarePen } from '@lucide/vue'
import { refDebounced } from '@vueuse/core'
import { ListboxContent, ListboxFilter, ListboxItem, ListboxRoot } from 'reka-ui'
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import ErrorState from '@/components/shared/ErrorState.vue'
import HighlightText from '@/components/shared/HighlightText.vue'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { useConversations, useConversationSearch } from '@/composables/useConversations'
import { shortAge } from '@/lib/shortAge'
import { messageHash } from '@/router'
import type { ConversationMatch } from '@/schemas/conversation'
import { useUiStore } from '@/stores/ui'

const RECENT = 8
const TYPING_MS = 150
const ITEM =
  'flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-left outline-none data-highlighted:bg-accent'

const emit = defineEmits<{ newChat: [] }>()

const ui = useUiStore()
const router = useRouter()

const typed = ref('')
const query = refDebounced(typed, TYPING_MS)
const recent = useConversations()
const search = useConversationSearch(query)

const searching = computed(() => !!typed.value.trim())
const matches = computed<ConversationMatch[]>(() =>
  searching.value
    ? (search.data.value ?? [])
    : (recent.data.value ?? []).slice(0, RECENT).map(({ id, title, updated_at }) => ({
        id,
        title,
        updated_at,
        position: null,
        snippet: null,
      })),
)
const error = computed(() => (searching.value ? search.error.value : recent.error.value))
// Only once the answer is about what's in the box.
const nothing = computed(
  () =>
    searching.value &&
    query.value === typed.value &&
    search.isSuccess.value &&
    !search.isPlaceholderData.value &&
    !matches.value.length,
)

// Enter always opens the first result.
const list = useTemplateRef('list')
watch(matches, async () => {
  await nextTick()
  list.value?.highlightFirstItem()
})
watch(
  () => ui.searchOpen,
  (open) => {
    if (open) typed.value = ''
  },
)

function open({ id, position }: ConversationMatch) {
  ui.searchOpen = false
  void router.push({ path: `/c/${id}`, hash: position === null ? '' : messageHash(position) })
}
function newChat() {
  ui.searchOpen = false
  emit('newChat')
}
</script>

<template>
  <Dialog v-model:open="ui.searchOpen">
    <DialogContent
      :show-close-button="false"
      class="top-[12dvh] translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-xl"
    >
      <DialogTitle class="sr-only">Search chats</DialogTitle>
      <DialogDescription class="sr-only">Finds titles and messages.</DialogDescription>
      <ListboxRoot ref="list" highlight-on-hover>
        <div class="flex items-center gap-3 border-b px-4">
          <Search class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <ListboxFilter
            v-model="typed"
            auto-focus
            maxlength="200"
            placeholder="Search chats…"
            aria-label="Search chats"
            class="h-12 w-full bg-transparent text-base outline-none placeholder:text-muted-foreground"
          />
        </div>
        <ErrorState
          v-if="error"
          class="m-2"
          :error="error"
          title="Couldn't search your chats"
          @retry="searching ? search.refetch() : recent.refetch()"
        />
        <p v-else-if="nothing" class="px-4 py-8 text-center text-muted-foreground">
          No chat mentions “{{ typed.trim() }}”.
        </p>
        <ListboxContent class="max-h-[min(26rem,60dvh)] overflow-y-auto p-2 empty:hidden">
          <ListboxItem v-if="!searching" value="new" :class="ITEM" @select="newChat">
            <SquarePen class="size-4 text-muted-foreground" aria-hidden="true" /> New chat
          </ListboxItem>
          <ListboxItem
            v-for="match in error ? [] : matches"
            :key="match.id"
            :value="match.id"
            :class="ITEM"
            @select="open(match)"
          >
            <span class="min-w-0 flex-1">
              <HighlightText
                class="block truncate"
                :text="match.title || 'Untitled'"
                :words="searching ? query : ''"
              />
              <HighlightText
                v-if="match.snippet"
                class="mt-0.5 line-clamp-2 text-xs leading-relaxed text-muted-foreground"
                :text="match.snippet"
                :words="query"
              />
            </span>
            <time
              :datetime="match.updated_at"
              class="shrink-0 self-start pt-1 font-mono text-[0.625rem] text-muted-foreground"
              >{{ shortAge(match.updated_at) }}</time
            >
          </ListboxItem>
        </ListboxContent>
      </ListboxRoot>
    </DialogContent>
  </Dialog>
</template>
