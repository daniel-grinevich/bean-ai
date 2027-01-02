<script setup lang="ts">
import { computed } from 'vue'
import { drawBar } from '@/lib/asciiGauges'
import type { GpuCard } from '@/schemas/gpuStats'
import AsciiFan from './AsciiFan.vue'
import ReadingBox from './ReadingBox.vue'

const BAR_WIDTH = 10
// These cards slow themselves down at 95 °C.
const HOT_CELSIUS = 80
const GB = 1024 ** 3

const props = defineProps<{ card: GpuCard }>()

const share = (part: number | null, whole: number | null) => (part && whole ? part / whole : 0)
const text = (value: number | null, show: (value: number) => string) =>
  value === null ? 'n/a' : show(value)

const readings = computed(() => {
  const { load, memory_used_bytes, memory_total_bytes, watts, watts_limit } = props.card
  return [
    { name: 'Load', ratio: load ?? 0, value: text(load, (v) => `${Math.round(v * 100)}%`) },
    {
      name: 'VRAM',
      ratio: share(memory_used_bytes, memory_total_bytes),
      value: text(memory_used_bytes, (v) => `${(v / GB).toFixed(1)} GB`),
    },
    {
      name: 'Power',
      ratio: share(watts, watts_limit),
      value: text(watts, (v) => `${Math.round(v)} W`),
    },
  ].map((reading) => ({ ...reading, bar: drawBar(reading.ratio, BAR_WIDTH) }))
})
</script>

<template>
  <ReadingBox :title="`GPU ${card.index} ${card.name.replace('NVIDIA GeForce ', '')}`">
    <div class="flex items-center gap-3">
      <AsciiFan :speed="card.fan ?? 0" class="shrink-0" />
      <dl class="min-w-0 flex-1 space-y-0.5 text-xs leading-tight">
        <div class="pb-0.5">
          <dt class="sr-only">Temperature</dt>
          <dd
            class="text-base leading-none"
            :class="{ 'text-destructive': (card.celsius ?? 0) >= HOT_CELSIUS }"
          >
            {{ text(card.celsius, (v) => `${Math.round(v)}°C`) }}
          </dd>
        </div>
        <div
          v-for="{ name, bar, value } in readings"
          :key="name"
          class="flex justify-between gap-2"
        >
          <dt class="w-[5ch] shrink-0 text-muted-foreground">{{ name }}</dt>
          <dd aria-hidden="true">
            <span class="text-primary">{{ bar.filled }}</span
            ><span class="text-muted-foreground/40">{{ bar.empty }}</span>
          </dd>
          <dd class="w-[6ch] text-right whitespace-nowrap">{{ value }}</dd>
        </div>
      </dl>
    </div>
  </ReadingBox>
</template>
