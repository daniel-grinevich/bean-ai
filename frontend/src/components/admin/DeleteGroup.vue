<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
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
import { Button } from '@/components/ui/button'
import { useDeleteGroup } from '@/composables/useAdmin'
import type { Group } from '@/schemas/admin'

const props = defineProps<{ group: Group }>()

const router = useRouter()
const remove = useDeleteGroup()
const asking = ref(false)

// mutateAsync, not onSuccess: this component is gone once the group list has reloaded.
async function confirm() {
  try {
    await remove.mutateAsync(props.group.id)
  } catch {
    return // useDeleteGroup has shown why
  }
  await router.push('/admin')
}
</script>

<template>
  <div>
    <Button variant="destructive" :disabled="remove.isPending.value" @click="asking = true">
      Delete group
    </Button>
    <AlertDialog v-model:open="asking">
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete {{ group.name }}?</AlertDialogTitle>
          <AlertDialogDescription>
            Its members lose what this group gives them.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" @click="confirm">Delete</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </div>
</template>
