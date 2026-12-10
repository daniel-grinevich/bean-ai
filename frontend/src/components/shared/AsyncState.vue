<script setup lang="ts" generic="T">
// Shows one region of server data in one of four states: data, loading, empty or error.
// It takes plain state pieces, not a query object, and renders no element of its own: the parent
// places it and its slots own their content.
//
// Pass `loading` from the query's `isLoading`, not `isPending`: a query that can't run yet (for
// example skipToken while there's no id) stays pending forever, and would show a skeleton forever.
//
// Order: data first (so a failed background refetch keeps showing the last good data), then
// loading, then error. With no data, no load and no error (a query that is skipped) it renders
// nothing.
import ErrorState from './ErrorState.vue'
import ListSkeleton from './skeletons/ListSkeleton.vue'

const props = defineProps<{
  data: T | undefined
  loading: boolean
  error: Error | null
  // When to show the empty slot. Default: data is an empty array.
  isEmpty?: (data: T) => boolean
}>()

const emit = defineEmits<{ retry: [] }>()

defineSlots<{
  default(props: { data: T }): unknown
  loading(): unknown
  empty(): unknown
  error(props: { error: Error; retry: () => void }): unknown
}>()

const empty = (data: T) =>
  props.isEmpty ? props.isEmpty(data) : Array.isArray(data) && !data.length
const retry = () => emit('retry')
</script>

<template>
  <template v-if="data !== undefined">
    <slot v-if="empty(data)" name="empty" />
    <slot v-else :data="data" />
  </template>
  <slot v-else-if="loading" name="loading">
    <ListSkeleton />
  </slot>
  <slot v-else-if="error" name="error" :error="error" :retry="retry">
    <ErrorState :error="error" @retry="retry" />
  </slot>
</template>
