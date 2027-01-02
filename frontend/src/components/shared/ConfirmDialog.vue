<script setup lang="ts" generic="T">
// Asks before something that is hard to undo. The model is what it asks about: set it to open the
// dialog; it goes back to null when the dialog closes.
import { shallowRef, watch } from 'vue'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import type { ButtonVariants } from '@/components/ui/button'

defineProps<{ confirmLabel: string; confirmVariant?: ButtonVariants['variant'] }>()
const target = defineModel<T | null>({ required: true })
const emit = defineEmits<{ confirm: [target: T] }>()

defineSlots<{
  title(props: { target: T }): unknown
  default(props: { target: T }): unknown
}>()

// AlertDialogAction closes the dialog before its own click handler runs, so by then `target` is
// already null. Keep the last one for the handler, and for the text while the dialog fades out.
const lastTarget = shallowRef<T | null>(null)
watch(
  target,
  (value) => {
    if (value !== null) lastTarget.value = value
  },
  { immediate: true },
)

function confirm() {
  if (lastTarget.value !== null) emit('confirm', lastTarget.value)
}
</script>

<template>
  <AlertDialog :open="target !== null" @update:open="(open) => !open && (target = null)">
    <AlertDialogContent v-if="lastTarget !== null">
      <AlertDialogHeader>
        <AlertDialogTitle><slot name="title" :target="lastTarget" /></AlertDialogTitle>
        <AlertDialogDescription><slot :target="lastTarget" /></AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>Cancel</AlertDialogCancel>
        <AlertDialogAction :variant="confirmVariant" @click="confirm">
          {{ confirmLabel }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
