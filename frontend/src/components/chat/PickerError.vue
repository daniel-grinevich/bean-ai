<script setup lang="ts">
// Stands in for a composer picker whose options failed to load: says so, and retries on click.
import { RotateCcw } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

defineProps<{ label: string; error: Error }>()
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        class="-ml-2 h-6 gap-1 px-2 text-xs font-normal text-destructive"
        @click="emit('retry')"
      >
        {{ label }} unavailable <RotateCcw class="size-3" />
      </Button>
    </TooltipTrigger>
    <TooltipContent>{{ error.message }} · click to retry</TooltipContent>
  </Tooltip>
</template>
