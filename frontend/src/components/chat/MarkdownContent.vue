<script setup lang="ts">
import { useThrottledValue } from '@tanstack/vue-pacer'
import { useClipboard } from '@vueuse/core'
import { computed } from 'vue'
import { toast } from 'vue-sonner'
import { ChevronRight } from '@lucide/vue'
import DataTable from '@/components/DataTable.vue'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { highlighter, loadHighlighter, toSegments } from '@/lib/markdown'

const props = defineProps<{ text: string; streaming?: boolean }>()

// Re-parsing markdown on every token is wasteful; while streaming, render at most ~12 times a second.
const [throttledText] = useThrottledValue(() => props.text, { wait: 80 })
const source = computed(() => (props.streaming ? throttledText.value : props.text))

const segments = computed(() => {
  void highlighter.value // re-render once Shiki has loaded
  return toSegments(source.value)
})

// Shiki loads in the background; segments re-render when it's ready. Not DOM work, so no onMounted.
void loadHighlighter()

const { copy } = useClipboard({ legacy: true })
async function onClick(e: MouseEvent) {
  const button = e.target instanceof Element ? e.target.closest('[data-copy]') : null
  if (!(button instanceof HTMLButtonElement)) return
  const code = button.closest('.code-block')?.querySelector('pre')?.textContent ?? ''
  await copy(code)
  button.textContent = 'Copied'
  toast.success('Copied to clipboard')
  setTimeout(() => (button.textContent = 'Copy'), 1500)
}
</script>

<template>
  <div class="prose-bean" @click="onClick">
    <template v-for="(seg, i) in segments" :key="i">
      <!-- markdown-it runs with html: false, so this is escaped markdown output, not raw HTML. -->
      <div v-if="seg.kind === 'html'" v-html="seg.html" />
      <div v-else>
        <DataTable :columns="seg.columns" :rows="seg.rows" :caption="`Table ${i + 1}`" />
        <Collapsible v-if="seg.raw" class="-mt-1 mb-3 text-xs text-muted-foreground">
          <CollapsibleTrigger as-child>
            <Button variant="ghost" size="xs" class="group -ml-2 text-muted-foreground">
              <ChevronRight class="transition-transform group-data-[state=open]:rotate-90" />
              Raw JSON
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent>
            <pre class="mt-2 overflow-auto rounded-md bg-muted p-3">{{ seg.raw }}</pre>
          </CollapsibleContent>
        </Collapsible>
      </div>
    </template>
  </div>
</template>
