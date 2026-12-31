<script setup lang="ts">
import { computed, ref } from 'vue'
import OptionPicker from '@/components/shared/OptionPicker.vue'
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
import { useGpuLock, useSwitchModel } from '@/composables/useGpuLock'
import { useModelLabel, useModels, useSelectedModel } from '@/composables/useModels'
import type { ModelInfo } from '@/schemas/model'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const models = useModels()
const label = useModelLabel()
const current = useSelectedModel()
const { lock } = useGpuLock()
const switchModel = useSwitchModel()

// Someone else holds the GPUs, so only they can switch.
const otherHolder = computed(() => {
  const holder = lock.data.value?.holder
  return holder && !holder.is_you ? holder.name : null
})
const canSwitchTo = (m: ModelInfo) =>
  !m.available &&
  !lock.data.value?.switching &&
  !otherHolder.value &&
  !!lock.data.value?.switchable.includes(m.id)

function note(m: ModelInfo) {
  if (m.available) return m.provider === 'vllm' ? 'running' : ''
  if (m.provider !== 'vllm') return 'key not set'
  if (lock.data.value?.switching) {
    return lock.data.value.switching.model_id === m.id ? 'loading…' : 'GPUs busy'
  }
  if (canSwitchTo(m)) return 'switch, about 1 min'
  return otherHolder.value ? `${otherHolder.value} has the GPUs` : 'not running'
}

// Picking a local model that isn't running asks first, because it stops the one that is.
const target = ref<string | null>(null)
const confirmOpen = ref(false)
const selected = computed({
  get: () => current.value,
  set: (id) => {
    const model = models.data.value?.models.find((m) => m.id === id)
    if (model && canSwitchTo(model)) {
      target.value = model.id
      confirmOpen.value = true
    } else {
      ui.model = id
    }
  },
})

function confirmSwitch() {
  const id = target.value
  if (id) switchModel.mutate(id, { onSuccess: () => (ui.model = id) })
  confirmOpen.value = false
}
</script>

<template>
  <OptionPicker
    v-model="selected"
    label="Model"
    :options="models.data.value?.models"
    :loading="models.isLoading.value"
    :error="models.error.value"
    :is-disabled="(m) => !m.available && !canSwitchTo(m)"
    @retry="models.refetch()"
  >
    <template #value="{ option }">{{ option.label }}</template>
    <template #option="{ option }">
      {{ option.label }}
      <span v-if="note(option)" class="text-xs text-muted-foreground">{{ note(option) }}</span>
    </template>
  </OptionPicker>

  <AlertDialog v-model:open="confirmOpen">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>Switch the GPUs to {{ label(target) }}?</AlertDialogTitle>
        <AlertDialogDescription>
          This stops {{ label(lock.data.value?.model_id ?? null) ?? 'the running model' }} for
          everyone and cuts off any reply it's writing. Local models can't be used for about a
          minute. Cloud models keep working.
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>Cancel</AlertDialogCancel>
        <AlertDialogAction @click="confirmSwitch">Switch model</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
