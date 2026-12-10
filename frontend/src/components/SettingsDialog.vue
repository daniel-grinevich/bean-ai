<script setup lang="ts">
import { useForm } from '@tanstack/vue-form'
import { watch } from 'vue'
import { toast } from 'vue-sonner'
import * as z from 'zod/mini'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
  FieldLegend,
  FieldSet,
  FieldTitle,
} from '@/components/ui/field'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'
import { parseTheme, type ThemePreference, themePreference, useUiStore } from '@/stores/ui'

const ui = useUiStore()

const settingsSchema = z.object({
  theme: themePreference,
  enterToSend: z.boolean(),
})

const form = useForm({
  defaultValues: { theme: ui.theme, enterToSend: ui.enterToSend },
  validators: { onSubmit: settingsSchema },
  onSubmit: ({ value }) => {
    ui.theme = value.theme
    ui.enterToSend = value.enterToSend
    ui.settingsOpen = false
    toast.success('Settings saved')
  },
})

// Start from the saved values every time the dialog opens.
watch(
  () => ui.settingsOpen,
  (open) => open && form.reset({ theme: ui.theme, enterToSend: ui.enterToSend }),
)

const themes: { value: ThemePreference; label: string }[] = [
  { value: 'system', label: 'System' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
]
</script>

<template>
  <Dialog v-model:open="ui.settingsOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>Settings</DialogTitle>
        <DialogDescription>Saved in this browser.</DialogDescription>
      </DialogHeader>
      <form id="settings-form" @submit.prevent="form.handleSubmit()">
        <FieldGroup>
          <form.Field name="theme">
            <template #default="{ field }">
              <FieldSet>
                <FieldLegend variant="label">Theme</FieldLegend>
                <RadioGroup
                  :model-value="field.state.value"
                  class="grid grid-cols-3 gap-2"
                  @update:model-value="
                    (v) => field.handleChange(parseTheme(v) ?? field.state.value)
                  "
                >
                  <FieldLabel v-for="t in themes" :key="t.value" :for="`theme-${t.value}`">
                    <Field orientation="horizontal">
                      <RadioGroupItem :id="`theme-${t.value}`" :value="t.value" />
                      <FieldContent>
                        <FieldTitle>{{ t.label }}</FieldTitle>
                      </FieldContent>
                    </Field>
                  </FieldLabel>
                </RadioGroup>
                <FieldError :errors="field.state.meta.errors" />
              </FieldSet>
            </template>
          </form.Field>
          <form.Field name="enterToSend">
            <template #default="{ field }">
              <Field orientation="horizontal">
                <FieldContent>
                  <FieldLabel for="enter-to-send">Enter sends the message</FieldLabel>
                  <FieldDescription>
                    Off: use ⌘/Ctrl+Enter to send and Enter for a new line.
                  </FieldDescription>
                </FieldContent>
                <Switch
                  id="enter-to-send"
                  :model-value="field.state.value"
                  @update:model-value="(v) => field.handleChange(v)"
                />
              </Field>
            </template>
          </form.Field>
        </FieldGroup>
      </form>
      <DialogFooter>
        <Button variant="outline" @click="ui.settingsOpen = false">Cancel</Button>
        <Button type="submit" form="settings-form">Save</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
