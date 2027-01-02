<script setup lang="ts">
import { Ellipsis, MessageSquare, Search, Trash2 } from '@lucide/vue'
import { shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import AccountMenu from '@/components/AccountMenu.vue'
import BeanMark from '@/components/BeanMark.vue'
import SidebarToggle from '@/components/SidebarToggle.vue'
import AsyncState from '@/components/shared/AsyncState.vue'
import ConfirmDialog from '@/components/shared/ConfirmDialog.vue'
import ErrorState from '@/components/shared/ErrorState.vue'
import IconButton from '@/components/shared/IconButton.vue'
import ListSkeleton from '@/components/shared/skeletons/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Kbd, KbdGroup } from '@/components/ui/kbd'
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

const pendingDelete = shallowRef<ConversationSummary | null>(null)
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
        <div class="flex items-center gap-1">
          <IconButton
            label="Search chats"
            class="bg-sidebar-accent text-sidebar-accent-foreground"
            @click="openSearch"
          >
            <Search />
            <template #tooltip> Search chats <Kbd v-if="!isMobile" class="ml-1">⌘K</Kbd> </template>
          </IconButton>
          <SidebarToggle />
        </div>
      </div>
      <Button
        variant="ghost"
        class="h-10 justify-start gap-3 bg-sidebar-accent px-3 text-sidebar-accent-foreground"
        @click="emit('newChat')"
      >
        <MessageSquare /> New chat
        <KbdGroup v-if="!isMobile" class="ml-auto">
          <Kbd v-for="key in ['⌘', '⇧', 'O']" :key="key" class="bg-foreground/8">{{ key }}</Kbd>
        </KbdGroup>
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
                        <DropdownMenuItem variant="destructive" @select="pendingDelete = c">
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

    <ConfirmDialog
      v-model="pendingDelete"
      confirm-label="Delete"
      confirm-variant="destructive"
      @confirm="remove.mutate($event.id)"
    >
      <template #title>Delete this conversation?</template>
      <template #default="{ target }">“{{ target.title }}” will be removed for good.</template>
    </ConfirmDialog>
  </Sidebar>
</template>
