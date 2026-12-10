<script setup lang="ts">
import { Ellipsis, MessageSquare, SquarePen, Trash2 } from '@lucide/vue'
import { formatTimeAgo } from '@vueuse/core'
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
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
  SidebarSeparator,
  useSidebar,
} from '@/components/ui/sidebar'
import {
  useConversations,
  useCurrentConversationId,
  useDeleteConversation,
} from '@/composables/useConversations'
import type { ConversationSummary } from '@/schemas/conversation'

const emit = defineEmits<{ newChat: [] }>()

const { open, isMobile, setOpenMobile } = useSidebar()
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

const timeAgo = (iso: string) => formatTimeAgo(new Date(iso))
</script>

<template>
  <!-- Collapsed on desktop it slides off screen; inert keeps its links out of the tab order. -->
  <Sidebar :inert="(!isMobile && !open) || undefined">
    <SidebarHeader>
      <Button variant="outline" class="justify-start" @click="emit('newChat')">
        <SquarePen /> New chat
        <Kbd v-if="!isMobile" class="ml-auto">⌘K</Kbd>
      </Button>
    </SidebarHeader>
    <SidebarSeparator class="mx-0" />
    <SidebarContent>
      <SidebarGroup>
        <SidebarGroupLabel>Recent</SidebarGroupLabel>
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
                    <SidebarMenuButton as-child size="lg" :is-active="currentId === c.id">
                      <RouterLink
                        :to="`/c/${c.id}`"
                        :aria-current="currentId === c.id ? 'page' : undefined"
                      >
                        <MessageSquare class="text-muted-foreground" aria-hidden="true" />
                        <span class="flex min-w-0 flex-col">
                          <span class="truncate">{{ c.title || 'Untitled' }}</span>
                          <span class="text-xs font-normal text-muted-foreground">
                            {{ timeAgo(c.updated_at) }}
                          </span>
                        </span>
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
