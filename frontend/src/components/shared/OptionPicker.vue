<script setup lang="ts" generic="T extends { id: string }">
// A small dropdown over a list from the server. It owns the select and its loading and error
// states; the parent says what a chosen option (#value) and a listed one (#option) look like.
import { cn } from 'cn'
import type { AcceptableValue } from 'reka-ui'
import { computed } from 'vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import AsyncState from './AsyncState.vue'
import PickerError from './PickerError.vue'

const props = defineProps<{
  // For the trigger.
  class?: string
  // What is being picked, as a singular: "Model".
  label: string
  options: T[] | undefined
  loading: boolean
  error: Error | null
  isDisabled?: (option: T) => boolean
}>()
const selected = defineModel<string | null>({ required: true })
const emit = defineEmits<{ retry: [] }>()

defineSlots<{
  value(props: { option: T }): unknown
  option(props: { option: T }): unknown
}>()

const current = computed(() => props.options?.find((o) => o.id === selected.value))

function choose(value: AcceptableValue) {
  if (typeof value === 'string') selected.value = value
}
</script>

<template>
  <AsyncState
    :data="options"
    :loading="loading"
    :error="error"
    :is-empty="() => false"
    @retry="emit('retry')"
  >
    <template #loading>
      <Skeleton class="h-4 w-24" :aria-label="`Loading ${label.toLowerCase()}s`" />
    </template>
    <template #error="{ error: failure, retry }">
      <PickerError :label="`${label}s`" :error="failure" @retry="retry" />
    </template>
    <template #default="{ data }">
      <Select :model-value="selected ?? undefined" @update:model-value="choose">
        <SelectTrigger
          size="sm"
          :class="
            cn(
              'min-w-0 border-transparent bg-transparent px-2 text-[0.8125rem] font-normal text-muted-foreground shadow-none hover:bg-muted hover:text-foreground *:data-[slot=select-value]:block *:data-[slot=select-value]:truncate dark:bg-transparent',
              props.class,
            )
          "
          :aria-label="`Choose ${label.toLowerCase()}`"
        >
          <SelectValue :placeholder="label">
            <slot v-if="current" name="value" :option="current" />
            <template v-else>{{ label }}</template>
          </SelectValue>
        </SelectTrigger>
        <SelectContent position="popper" align="start" class="min-w-60">
          <SelectLabel>{{ label }}</SelectLabel>
          <SelectItem v-for="o in data" :key="o.id" :value="o.id" :disabled="isDisabled?.(o)">
            <slot name="option" :option="o" />
          </SelectItem>
        </SelectContent>
      </Select>
    </template>
  </AsyncState>
</template>
