<script setup lang="ts">
// Who has the GPUs, how long for, and the button to take or release them.
import { watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { toast } from 'vue-sonner'
import AsciiSpinner from '@/components/shared/AsciiSpinner.vue'
import AsyncState from '@/components/shared/AsyncState.vue'
import CountdownText from '@/components/shared/CountdownText.vue'
import StatusLabel from '@/components/shared/StatusLabel.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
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
        <Tooltip>
          <TooltipTrigger as-child>
            <StatusLabel :on="data.online" tabindex="0" class="rounded-sm">
              <span
                class="max-w-48 truncate"
                :class="{
                  'text-foreground': data.holder?.is_you,
                  'max-sm:sr-only': data.holder,
                }"
                >{{ owner(data) }}</span
              >
              <CountdownText
                v-if="secondsLeft !== null"
                :seconds="secondsLeft"
                aria-label="Time left"
                :class="{ 'text-primary': data.holder?.is_you }"
              />
            </StatusLabel>
          </TooltipTrigger>
          <TooltipContent class="max-w-64">
            <template v-if="!data.online">Local models can't be used right now.</template>
            <template v-else>
              Running {{ modelLabel(data.model_id) }}.
              <template v-if="data.holder?.is_you">
                Each message to a local model gives you another 30 minutes.
              </template>
              <template v-else-if="data.holder">You can still chat with this model.</template>
            </template>
          </TooltipContent>
        </Tooltip>
        <Button
          v-if="data.holder?.is_you"
          size="sm"
          variant="outline"
          :disabled="release.isPending.value"
          @click="release.mutate()"
        >
          Release
        </Button>
        <Button
          v-else-if="data.online && !data.holder"
          size="sm"
          variant="outline"
          :disabled="take.isPending.value"
          @click="take.mutate()"
        >
          Take
        </Button>
      </div>
    </template>
  </AsyncState>
</template>
