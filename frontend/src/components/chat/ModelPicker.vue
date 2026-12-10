<script setup lang="ts">
import AsyncState from '@/components/shared/AsyncState.vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { useModels, useSelectedModel } from '@/composables/useModels'
import { useUiStore } from '@/stores/ui'
import PickerError from './PickerError.vue'

const ui = useUiStore()
const models = useModels()
const selected = useSelectedModel()

function choose(value: unknown) {
  if (typeof value === 'string') ui.model = value
}
</script>

<template>
  <AsyncState
    :data="models.data.value"
    :loading="models.isLoading.value"
    :error="models.error.value"
    @retry="models.refetch()"
  >
    <template #loading><Skeleton class="h-4 w-24" aria-label="Loading models" /></template>
    <template #error="{ error, retry }">
      <PickerError label="Models" :error="error" @retry="retry" />
    </template>
    <template #default="{ data }">
      <Select :model-value="selected ?? undefined" @update:model-value="choose">
        <SelectTrigger
          size="sm"
          class="-ml-2 h-6 border-transparent bg-transparent px-2 text-xs text-muted-foreground shadow-none dark:bg-transparent"
          aria-label="Choose model"
        >
          <SelectValue placeholder="Model" />
        </SelectTrigger>
        <SelectContent position="popper" align="start" class="min-w-52">
          <SelectLabel>Model</SelectLabel>
          <SelectItem v-for="m in data.models" :key="m.id" :value="m.id" :disabled="!m.available">
            {{ m.label }}
            <span v-if="!m.available" class="text-xs text-muted-foreground">key not set</span>
          </SelectItem>
        </SelectContent>
      </Select>
    </template>
  </AsyncState>
</template>
