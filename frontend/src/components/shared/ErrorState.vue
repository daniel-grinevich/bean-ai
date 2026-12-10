<script setup lang="ts">
// A compact "couldn't load" message with a retry button, for a failed data region.
import { RotateCcw, TriangleAlert } from '@lucide/vue'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'

withDefaults(defineProps<{ error: Error; title?: string }>(), { title: "Couldn't load this" })
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <Alert variant="destructive" role="alert">
    <TriangleAlert aria-hidden="true" />
    <AlertTitle>{{ title }}</AlertTitle>
    <AlertDescription class="flex flex-col items-start gap-2">
      <span>{{ error.message }}</span>
      <Button size="sm" variant="outline" @click="emit('retry')"><RotateCcw /> Try again</Button>
    </AlertDescription>
  </Alert>
</template>
