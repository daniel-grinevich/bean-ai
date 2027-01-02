<script setup lang="ts">
// Who has the GPUs and how long for. It opens a panel with the padlock, the button to take or release
// them, and the readings.
import { Lock, LockOpen } from '@lucide/vue'
import { computed, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { toast } from 'vue-sonner'
import AsciiLock from '@/components/gpus/AsciiLock.vue'
import GpuReadings from '@/components/gpus/GpuReadings.vue'
import AsciiSpinner from '@/components/shared/AsciiSpinner.vue'
import AsyncState from '@/components/shared/AsyncState.vue'
import CountdownText from '@/components/shared/CountdownText.vue'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Skeleton } from '@/components/ui/skeleton'
import { useGpuLock, useReleaseGpuLock, useTakeGpuLock } from '@/composables/useGpuLock'
import { useModelLabel } from '@/composables/useModels'
import { queryKeys } from '@/lib/queryKeys'
import type { GpuLock } from '@/schemas/gpuLock'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const queryClient = useQueryClient()
const { lock, secondsLeft, switching, switchSecondsLeft } = useGpuLock()
const take = useTakeGpuLock()
const release = useReleaseGpuLock()
const modelLabel = useModelLabel()

function change() {
  if (lock.data.value?.holder?.is_you) release.mutate()
  else take.mutate()
}
const changing = computed(() => take.isPending.value || release.isPending.value)

// Say how a switch ended. If the new model doesn't start, the GPUs load the old one again, so what
// counts is the first model we saw loading.
let wanted: string | null = null
watch(
  () => switching.value?.model_id ?? null,
  (loading) => {
    if (loading) {
      wanted ??= loading
      return
    }
    const now = lock.data.value
    if (!wanted || !now) return
    void queryClient.invalidateQueries({ queryKey: queryKeys.models })
    const id = wanted
    wanted = null
    if (now.model_id !== id) {
      toast.error(`${modelLabel(id)} didn't load`, {
        description: now.model_id
          ? `The GPUs are running ${modelLabel(now.model_id)}.`
          : "The GPUs aren't answering.",
      })
    } else if (ui.model === id) {
      toast.success(`${modelLabel(id)} is ready`)
    } else {
      toast.success(`${modelLabel(id)} is ready`, {
        action: { label: 'Use it', onClick: () => (ui.model = id) },
      })
    }
  },
  { immediate: true },
)

function action({ online, holder }: GpuLock) {
  if (holder?.is_you) return 'Release'
  return online && !holder ? 'Take' : null
}

function note({ online, holder }: GpuLock) {
  if (!online) return "Local models can't be used right now."
  if (!holder) return 'Your next message takes the lock.'
  return holder.is_you ? 'Each message gives you 30 more minutes.' : 'You can still chat with it.'
}

function owner({ online, holder }: GpuLock) {
  if (!online) return 'GPUs offline'
  if (!holder) return 'GPUs free'
  return holder.is_you ? 'You have the GPUs' : `${holder.name} has the GPUs`
}
</script>

<template>
  <AsyncState
    :data="lock.data.value"
    :loading="lock.isLoading.value"
    :error="lock.error.value"
    @retry="lock.refetch()"
  >
    <template #loading><Skeleton class="h-4 w-28" aria-label="Loading GPU status" /></template>
    <template #error="{ retry }">
      <Button size="sm" variant="ghost" @click="retry">GPU status unavailable</Button>
    </template>
    <template #default="{ data }">
      <p
        v-if="data.switching"
        role="status"
        class="flex min-w-0 items-center gap-2 text-[0.8125rem] text-muted-foreground"
      >
        <AsciiSpinner />
        <span class="max-w-56 truncate max-sm:sr-only"
          >Loading {{ modelLabel(data.switching.model_id) }}</span
        >
        <CountdownText
          v-if="switchSecondsLeft"
          :seconds="switchSecondsLeft"
          aria-label="Estimated time left"
          aria-live="off"
          class="text-primary"
        />
        <span v-else>almost there…</span>
      </p>
      <div v-else class="flex min-w-0 items-center gap-2 text-muted-foreground">
        <Popover>
          <PopoverTrigger
            class="flex min-w-0 items-center gap-2 rounded-md px-2 py-1.5 text-[0.8125rem] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
          >
            <component
              :is="data.holder ? Lock : LockOpen"
              class="size-3.5 shrink-0"
              :class="data.online ? 'text-primary' : 'text-muted-foreground/50'"
              aria-hidden="true"
            />
            <span
              class="max-w-48 truncate"
              :class="{ 'text-foreground': data.holder?.is_you, 'max-sm:sr-only': data.holder }"
              >{{ owner(data) }}</span
            >
            <CountdownText
              v-if="secondsLeft !== null"
              :seconds="secondsLeft"
              aria-label="Time left"
              :class="{ 'text-primary': data.holder?.is_you }"
            />
          </PopoverTrigger>
          <PopoverContent
            class="w-80 max-w-[calc(100vw-1rem)]"
            aria-label="GPUs"
            @open-auto-focus.prevent
          >
            <div class="flex items-center gap-4 bg-account px-4 py-3 text-white">
              <AsciiLock :locked="!!data.holder" class="shrink-0" />
              <div class="min-w-0">
                <p class="font-display text-sm leading-tight text-balance">{{ owner(data) }}</p>
                <p v-if="data.model_id" class="mt-2 text-[0.8125rem] font-medium">
                  {{ modelLabel(data.model_id) }}
                </p>
                <p class="mt-0.5 text-xs leading-snug text-pretty text-white/80">
                  {{ note(data) }}
                </p>
                <Button
                  v-if="action(data)"
                  size="xs"
                  class="mt-2.5 bg-white text-account hover:bg-white/90"
                  :disabled="changing"
                  @click="change"
                  >{{ action(data) }}</Button
                >
              </div>
            </div>
            <GpuReadings />
          </PopoverContent>
        </Popover>
      </div>
    </template>
  </AsyncState>
</template>
