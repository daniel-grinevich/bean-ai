<script setup lang="ts">
import { useHotkey } from '@tanstack/vue-hotkeys'
import ChatSearch from '@/components/ChatSearch.vue'
import ConversationSidebar from '@/components/ConversationSidebar.vue'
import SettingsDialog from '@/components/SettingsDialog.vue'
import { SidebarInset, SidebarProvider } from '@/components/ui/sidebar'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { focusComposer, useAppActions } from '@/composables/useAppActions'
import { useThemeClass } from '@/composables/useThemeClass'
import { useChatStore } from '@/stores/chat'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const chat = useChatStore()
const { newChat } = useAppActions()
useThemeClass()

// Global shortcuts. Enter/Shift+Enter live on the composer; ⌘B (toggle sidebar) is SidebarProvider's.
useHotkey('Mod+K', () => (ui.searchOpen = !ui.searchOpen))
// Not ⌘N: browsers keep that one for a new window.
useHotkey('Mod+Shift+O', () => newChat())
useHotkey('/', focusComposer)
useHotkey(
  'Escape',
  () => chat.stop(),
  () => ({ enabled: chat.isStreaming, preventDefault: false }),
)
</script>

<template>
  <TooltipProvider :delay-duration="300">
    <a
      href="#composer"
      class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:ring-2 focus:ring-ring"
    >
      Skip to message box
    </a>
    <!-- The sidebar's open state is the saved preference (bean:sidebar-open); 18rem wide. -->
    <SidebarProvider
      v-model:open="ui.sidebarOpen"
      class="h-dvh min-h-0 overflow-hidden bg-background text-foreground"
      style="--sidebar-width: 18rem"
    >
      <ConversationSidebar @new-chat="newChat" />
      <SidebarInset class="min-w-0 bg-transparent">
        <!-- SidebarProvider sets a 0ms tooltip delay; keep the app's 300ms for the main area. -->
        <TooltipProvider :delay-duration="300">
          <RouterView />
        </TooltipProvider>
      </SidebarInset>
    </SidebarProvider>
    <SettingsDialog />
    <ChatSearch @new-chat="newChat" />
    <Toaster rich-colors close-button position="top-center" />
  </TooltipProvider>
</template>
