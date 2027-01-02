<script setup lang="ts">
import { Ellipsis, Search, SquarePen, Trash2 } from '@lucide/vue'
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import AccountMenu from '@/components/AccountMenu.vue'
import BeanMark from '@/components/BeanMark.vue'
import SidebarToggle from '@/components/SidebarToggle.vue'
import AsyncState from '@/components/shared/AsyncState.vue'
import ErrorState from '@/components/shared/ErrorState.vue'
import ListSkeleton from '@/components/shared/skeletons/ListSkeleton.vue'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Kbd } from '@/components/ui/kbd'
import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from '@/components/ui/sidebar'
import {
  useConversations,
  useCurrentConversationId,
  useDeleteConversation,
} from '@/composables/useConversations'
import { shortAge } from '@/lib/shortAge'
import { useUiStore } from '@/stores/ui'
import type { ConversationSummary } from '@/schemas/conversation'

const emit = defineEmits<{ newChat: [] }>()

const { open, isMobile, setOpenMobile } = useSidebar()
const ui = useUiStore()
const route = useRoute()
const currentId = useCurrentConversationId()
const conversations = useConversations()
const remove = useDeleteConversation()

// On a phone the sidebar is a sheet over the page: close it whenever the page changes (a new chat
// or a conversation picked from it).
watch(
  () => route.fullPath,
  () => setOpenMobile(false),
)

function openSearch() {
  setOpenMobile(false)
  ui.searchOpen = true
}

// The dialog's open state is kept apart from the conversation it asks about: AlertDialogAction
// closes the dialog before its own click handler runs, so clearing the target on close would make
// "Delete" do nothing.
const pendingDelete = ref<ConversationSummary | null>(null)
const confirmOpen = ref(false)
function askDelete(conversation: ConversationSummary) {
  pendingDelete.value = conversation
  confirmOpen.value = true
}
function confirmDelete() {
  if (pendingDelete.value) remove.mutate(pendingDelete.value.id)
  confirmOpen.value = false
}
</script>

<template>
  <!-- Collapsed on desktop it slides off screen; inert keeps its links out of the tab order. -->
  <Sidebar :inert="(!isMobile && !open) || undefined">
    <SidebarHeader class="gap-3 px-3 pt-0 pb-2">
      <div class="flex h-14 items-center justify-between">
        <RouterLink
          to="/"
          class="flex w-fit items-center gap-2.5 rounded-sm px-2 font-display text-lg"
        >
          <BeanMark class="size-6 neon text-primary" />
          bean
        </RouterLink>
        <SidebarToggle />
      </div>
      <Button
        variant="outline"
        class="h-9 justify-start bg-card dark:bg-card"
        @click="emit('newChat')"
      >
        <SquarePen /> New chat
      </Button>
      <Button variant="ghost" class="-mt-2 h-9 justify-start" @click="openSearch">
        <Search /> Search chats
        <Kbd v-if="!isMobile" class="ml-auto">⌘K</Kbd>
      </Button>
    </SidebarHeader>
    <SidebarContent class="gap-4 px-1">
      <SidebarGroup>
        <SidebarGroupLabel>Recent chats</SidebarGroupLabel>
        <SidebarGroupContent>
          <nav aria-label="Conversations">
            <AsyncState
              :data="conversations.data.value"
              :loading="conversations.isLoading.value"
              :error="conversations.error.value"
              @retry="conversations.refetch()"
            >
              <template #loading>
                <ListSkeleton class="p-2" aria-label="Loading conversations" />
              </template>
              <template #error="{ error, retry }">
                <ErrorState :error="error" title="Couldn't load conversations" @retry="retry" />
              </template>
              <template #empty>
                <p class="px-2 py-3 text-sm text-muted-foreground">No conversations yet.</p>
              </template>
              <template #default="{ data }">
                <SidebarMenu>
                  <SidebarMenuItem v-for="c in data" :key="c.id">
                    <SidebarMenuButton class="h-9" as-child :is-active="currentId === c.id">
                      <RouterLink
                        :to="`/c/${c.id}`"
                        :aria-current="currentId === c.id ? 'page' : undefined"
                      >
                        <span class="min-w-0 flex-1 truncate">{{ c.title || 'Untitled' }}</span>
                        <time
                          :datetime="c.updated_at"
                          class="shrink-0 font-mono text-[0.625rem] font-normal text-muted-foreground"
                        >
                          {{ shortAge(c.updated_at) }}
                        </time>
                      </RouterLink>
                    </SidebarMenuButton>
                    <DropdownMenu>
                      <DropdownMenuTrigger as-child>
                        <SidebarMenuAction
                          show-on-hover
                          :aria-label="`Options for ${c.title || 'conversation'}`"
                        >
                          <Ellipsis />
                        </SidebarMenuAction>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem variant="destructive" @select="askDelete(c)">
                          <Trash2 /> Delete
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </SidebarMenuItem>
                </SidebarMenu>
              </template>
            </AsyncState>
          </nav>
        </SidebarGroupContent>
      </SidebarGroup>
    </SidebarContent>
    <AccountMenu />

    <AlertDialog v-model:open="confirmOpen">
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this conversation?</AlertDialogTitle>
          <AlertDialogDescription>
            “{{ pendingDelete?.title }}” will be removed for good.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" @click="confirmDelete">Delete</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </Sidebar>
</template>
