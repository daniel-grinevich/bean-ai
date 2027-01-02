<script setup lang="ts">
// Who is logged in, at the foot of the side panel, with the settings behind it. The menu works
// even when the account can't be loaded.
import { Bookmark, ChevronsUpDown, Monitor, Moon, Settings, Sun, Users } from '@lucide/vue'
import { useRouter } from 'vue-router'
import AsyncState from '@/components/shared/AsyncState.vue'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Skeleton } from '@/components/ui/skeleton'
import { useMe } from '@/composables/useMe'
import type { Me } from '@/schemas/me'
import { parseTheme, useUiStore } from '@/stores/ui'

const ui = useUiStore()
const router = useRouter()
const account = useMe()
const nameOf = (me: Me) => me.forgejo_username ?? me.email.split('@')[0] ?? me.email
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger
      aria-label="Account and settings"
      class="flex h-16 w-full shrink-0 cursor-pointer items-center gap-3 bg-account px-5 text-left text-white transition-colors outline-none hover:bg-account/90 focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-inset"
    >
      <AsyncState
        :data="account.data.value"
        :loading="account.isLoading.value"
        :error="account.error.value"
      >
        <template #loading>
          <Skeleton class="size-8 rounded-full bg-white/25" />
          <Skeleton class="h-4 w-28 bg-white/25" />
        </template>
        <template #error><span class="text-sm">Account unavailable</span></template>
        <template #default="{ data }">
          <span
            class="flex size-8 shrink-0 items-center justify-center rounded-full bg-white text-sm font-semibold text-account uppercase"
            aria-hidden="true"
          >
            {{ nameOf(data).charAt(0) }}
          </span>
          <span class="min-w-0 text-sm leading-tight">
            <span class="block truncate font-medium">{{ nameOf(data) }}</span>
            <span class="mt-0.5 block truncate text-xs text-white/80">{{ data.email }}</span>
          </span>
        </template>
      </AsyncState>
      <ChevronsUpDown class="ml-auto size-4 shrink-0 text-white/80" aria-hidden="true" />
    </DropdownMenuTrigger>
    <DropdownMenuContent side="top" align="start" :side-offset="8" :align-offset="12" class="w-64">
      <DropdownMenuLabel>Theme</DropdownMenuLabel>
      <DropdownMenuRadioGroup
        :model-value="ui.theme"
        @update:model-value="(v) => (ui.theme = parseTheme(v) ?? ui.theme)"
      >
        <DropdownMenuRadioItem value="light"><Sun /> Light</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="dark"><Moon /> Dark</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="system"><Monitor /> System</DropdownMenuRadioItem>
      </DropdownMenuRadioGroup>
      <DropdownMenuSeparator />
      <DropdownMenuItem @select="router.push('/memory')"><Bookmark /> Memory</DropdownMenuItem>
      <DropdownMenuItem v-if="account.data.value?.is_admin" @select="router.push('/admin')">
        <Users /> Admin
      </DropdownMenuItem>
      <DropdownMenuItem @select="ui.settingsOpen = true"><Settings /> Settings</DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
