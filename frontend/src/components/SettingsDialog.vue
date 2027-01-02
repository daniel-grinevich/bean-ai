<script setup lang="ts">
// Every setting applies as soon as you change it, so there is nothing to save.
import { MessageSquare, Monitor, Moon, Palette, Sun } from '@lucide/vue'
import type { Component } from 'vue'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldLabel,
  FieldLegend,
  FieldSet,
  FieldTitle,
} from '@/components/ui/field'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { parseTheme, type ThemePreference, useUiStore } from '@/stores/ui'

const ui = useUiStore()

const themes: { value: ThemePreference; label: string; icon: Component }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
]
</script>

<template>
  <Dialog v-model:open="ui.settingsOpen">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>Settings</DialogTitle>
        <DialogDescription>Saved in this browser.</DialogDescription>
      </DialogHeader>
      <!-- As high as the tallest tab, so the dialog doesn't jump. -->
      <Tabs default-value="appearance" class="min-h-40">
        <TabsList>
          <TabsTrigger value="appearance"><Palette /> Appearance</TabsTrigger>
          <TabsTrigger value="chat"><MessageSquare /> Chat</TabsTrigger>
        </TabsList>
        <TabsContent value="appearance">
          <FieldSet>
            <FieldLegend variant="label">Theme</FieldLegend>
            <RadioGroup
              :model-value="ui.theme"
              class="grid gap-2 sm:grid-cols-3"
              @update:model-value="(v) => (ui.theme = parseTheme(v) ?? ui.theme)"
            >
              <FieldLabel v-for="t in themes" :key="t.value" :for="`theme-${t.value}`">
                <Field orientation="horizontal">
                  <FieldContent>
                    <FieldTitle><component :is="t.icon" class="size-4" /> {{ t.label }}</FieldTitle>
                  </FieldContent>
                  <RadioGroupItem :id="`theme-${t.value}`" :value="t.value" />
                </Field>
              </FieldLabel>
            </RadioGroup>
          </FieldSet>
        </TabsContent>
        <TabsContent value="chat">
          <Field orientation="horizontal">
            <FieldContent>
              <FieldLabel for="enter-to-send">Enter sends the message</FieldLabel>
              <FieldDescription>
                Off: use ⌘/Ctrl+Enter to send and Enter for a new line.
              </FieldDescription>
            </FieldContent>
            <Switch id="enter-to-send" v-model="ui.enterToSend" />
          </Field>
        </TabsContent>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
