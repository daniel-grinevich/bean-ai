<script setup lang="ts">
// Placeholder for a conversation that is loading: a user message, then a reply.
import { Skeleton } from '@/components/ui/skeleton'
import TextSkeleton from './TextSkeleton.vue'
</script>

<template>
  <div class="space-y-6" aria-busy="true" aria-label="Loading conversation">
    <Skeleton class="ml-auto h-10 w-1/2 rounded-2xl" />
    <TextSkeleton :lines="3" />
  </div>
</template>
