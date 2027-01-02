<script setup lang="ts" generic="T extends { id: string }">
// A headed list from the server. The parent says what one row looks like.
import { useId } from 'vue'
import AsyncState from '@/components/shared/AsyncState.vue'
import ErrorState from '@/components/shared/ErrorState.vue'

defineProps<{
  title: string
  description: string
  items: T[] | undefined
  loading: boolean
  error: Error | null
  // Shown when the list is empty.
  empty: string
}>()
const emit = defineEmits<{ retry: [] }>()
defineSlots<{ row(props: { item: T }): unknown; footer?(): unknown }>()

const headingId = useId()
</script>

<template>
  <section :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-sm font-medium">{{ title }}</h2>
    <p class="mt-1 mb-3 text-sm text-muted-foreground">{{ description }}</p>
    <AsyncState :data="items" :loading="loading" :error="error" @retry="emit('retry')">
      <template #error="{ error: failure, retry }">
        <ErrorState :error="failure" @retry="retry" />
      </template>
      <template #empty>
        <p class="text-sm text-muted-foreground">{{ empty }}</p>
      </template>
      <template #default="{ data }">
        <ul class="divide-y divide-border border-y border-border">
          <li v-for="item in data" :key="item.id"><slot name="row" :item="item" /></li>
        </ul>
      </template>
    </AsyncState>
    <div v-if="$slots.footer" class="mt-3"><slot name="footer" /></div>
  </section>
</template>
