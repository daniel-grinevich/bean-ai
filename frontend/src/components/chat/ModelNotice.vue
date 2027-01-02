<script setup lang="ts">
// On top of the message box, inside its outline, when the chosen model can't be used: what it's waiting for, and the
// ways on. Bean never moves a chat from a local model to a cloud one by itself.
import { computed } from 'vue'
import AsciiBean from '@/components/shared/AsciiBean.vue'
import CountdownText from '@/components/shared/CountdownText.vue'
import { Button } from '@/components/ui/button'
import { useGpuLock } from '@/composables/useGpuLock'
import { useModels, useModelLabel, useSelectedModelInfo } from '@/composables/useModels'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const models = useModels()
const label = useModelLabel()
const selected = useSelectedModelInfo()
const { lock, switchSecondsLeft } = useGpuLock()

const local = computed(() => selected.value?.provider === 'vllm')
// A switch only matters to someone waiting for a local model.
const switching = computed(() => (local.value && lock.data.value?.switching) || null)

// The way on that changes least: a local model that runs, else the default, else anything usable.
const other = computed(() => {
  const usable = models.data.value?.models.filter((m) => m.available)
  return (
    (local.value && usable?.find((m) => m.provider === 'vllm')) ||
    usable?.find((m) => m.id === models.data.value?.default) ||
    usable?.[0]
  )
})
</script>

<template>
  <div
    v-if="selected && !selected.available"
    class="flex w-full flex-wrap items-center gap-x-4 gap-y-3 rounded-t-[calc(1rem-1px)] border-b bg-muted/60 px-4 py-3"
  >
    <AsciiBean v-if="switching" :rows="9" class="text-[0.3125rem]" />
    <div role="status" class="min-w-0 flex-1 basis-48 text-sm">
      <template v-if="switching">
        <p class="font-medium">
          Loading {{ label(switching.model_id) }}
          <CountdownText
            v-if="switchSecondsLeft"
            :seconds="switchSecondsLeft"
            aria-label="Estimated time left"
            aria-live="off"
            class="ml-1 text-primary"
          />
          <span v-else class="ml-1 font-normal text-muted-foreground">almost there…</span>
        </p>
        <p class="mt-0.5 text-[0.8125rem] text-muted-foreground">
          The GPUs are locked until it's ready. Keep writing.
        </p>
      </template>
      <template v-else>
        <p class="font-medium">
          {{ selected.label }} {{ local ? "isn't loaded" : 'has no API key' }}
        </p>
        <p class="mt-0.5 text-[0.8125rem] text-muted-foreground">
          Pick another model to send this message.
        </p>
      </template>
    </div>
    <Button
      v-if="other"
      size="sm"
      variant="outline"
      class="max-sm:w-full"
      @click="ui.model = other.id"
    >
      Use {{ other.label }} {{ switching ? 'meanwhile' : '' }}
    </Button>
  </div>
</template>
