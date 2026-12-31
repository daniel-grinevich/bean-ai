<script setup lang="ts">
import { FileText, LoaderCircle, TriangleAlert, X } from '@lucide/vue'
import { Button } from '@/components/ui/button'

defineProps<{
  name: string
  href?: string
  loading?: boolean
  error?: string
  removable?: boolean
}>()
const emit = defineEmits<{ remove: [] }>()
</script>

<template>
  <component
    :is="href ? 'a' : 'div'"
    :href="href"
    :target="href ? '_blank' : undefined"
    :rel="href ? 'noopener' : undefined"
    class="flex max-w-full items-center gap-2 rounded-lg border bg-card px-2.5 py-1.5 text-sm text-card-foreground"
    :class="{ 'border-destructive': error, 'hover:bg-accent': href }"
  >
    <TriangleAlert v-if="error" class="size-4 shrink-0 text-destructive" aria-hidden="true" />
    <LoaderCircle
      v-else-if="loading"
      class="size-4 shrink-0 animate-spin text-muted-foreground"
      aria-hidden="true"
    />
    <FileText v-else class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
    <span class="min-w-0">
      <span class="block truncate">{{ name }}</span>
      <span v-if="error" class="block text-xs text-destructive">{{ error }}</span>
      <span v-else-if="loading" class="sr-only">Uploading</span>
    </span>
    <Button
      v-if="removable"
      type="button"
      size="icon-xs"
      variant="ghost"
      :aria-label="`Remove ${name}`"
      @click="emit('remove')"
    >
      <X />
    </Button>
  </component>
</template>
