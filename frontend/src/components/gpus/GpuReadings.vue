<script setup lang="ts">
// Speed and temperatures, drawn like a terminal program.
import AsyncState from '@/components/shared/AsyncState.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { useGpuStats } from '@/composables/useGpuStats'
import GpuCardReadings from './GpuCardReadings.vue'
import ReadingBox from './ReadingBox.vue'

const stats = useGpuStats()
</script>

<template>
  <div class="space-y-2 p-3 font-mono">
    <AsyncState
      :data="stats.data.value"
      :loading="stats.isLoading.value"
      :error="stats.error.value"
      @retry="stats.refetch()"
    >
      <template #loading>
        <Skeleton v-for="n in 3" :key="n" class="h-22 w-full" aria-label="Loading GPU readings" />
      </template>
      <template #default="{ data }">
        <ReadingBox title="Speed">
          <p v-if="data.tokens_per_second !== null" class="flex items-baseline gap-2">
            <span class="text-base leading-none">{{ Math.round(data.tokens_per_second) }}</span>
            <span class="text-xs">tokens/s</span>
            <span class="ml-auto text-[0.6875rem] text-muted-foreground">last reply</span>
          </p>
          <p v-else class="text-xs text-muted-foreground">No replies in the last 6 hours</p>
        </ReadingBox>
        <GpuCardReadings v-for="card in data.cards" :key="card.index" :card="card" />
        <p v-if="!data.cards.length" class="text-xs text-muted-foreground">
          The cards aren't reporting. The server may be off.
        </p>
      </template>
    </AsyncState>
  </div>
</template>
