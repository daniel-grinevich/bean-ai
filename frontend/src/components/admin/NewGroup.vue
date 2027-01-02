<script setup lang="ts">
import { ref } from 'vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useCreateGroup } from '@/composables/useAdmin'

const name = ref('')
const create = useCreateGroup()

function add() {
  const wanted = name.value.trim()
  if (wanted) create.mutate(wanted, { onSuccess: () => (name.value = '') })
}
</script>

<template>
  <form class="flex gap-2" @submit.prevent="add">
    <Input
      v-model="name"
      aria-label="Name of the new group"
      placeholder="New group"
      maxlength="50"
    />
    <Button type="submit" variant="outline" :disabled="!name.trim() || create.isPending.value">
      Add group
    </Button>
  </form>
</template>
