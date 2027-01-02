<script setup lang="ts">
import { shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import ConfirmDialog from '@/components/shared/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import { useDeleteGroup } from '@/composables/useAdmin'
import type { Group } from '@/schemas/admin'

defineProps<{ group: Group }>()

const router = useRouter()
const remove = useDeleteGroup()
const asking = shallowRef<Group | null>(null)

// mutateAsync, not onSuccess: this component is gone once the group list has reloaded.
async function confirm(group: Group) {
  try {
    await remove.mutateAsync(group.id)
  } catch {
    return // useDeleteGroup has shown why
  }
  await router.push('/admin')
}
</script>

<template>
  <div>
    <Button variant="destructive" :disabled="remove.isPending.value" @click="asking = group">
      Delete group
    </Button>
    <ConfirmDialog
      v-model="asking"
      confirm-label="Delete"
      confirm-variant="destructive"
      @confirm="confirm"
    >
      <template #title="{ target }">Delete {{ target.name }}?</template>
      Its members lose what this group gives them.
    </ConfirmDialog>
  </div>
</template>
