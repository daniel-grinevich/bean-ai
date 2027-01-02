<script setup lang="ts">
// A button with only an icon, which always has a name and a tooltip. Everything else you pass, such
// as `disabled` or `type="submit"`, goes to the button.
import { Button, type ButtonVariants } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

defineOptions({ inheritAttrs: false })

withDefaults(
  defineProps<{
    // The button's accessible name, and its tooltip unless the slot says more.
    label: string
    variant?: ButtonVariants['variant']
    size?: ButtonVariants['size']
  }>(),
  { variant: 'ghost', size: 'icon' },
)

defineSlots<{ default(): unknown; tooltip?(): unknown }>()
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <Button type="button" :variant="variant" :size="size" :aria-label="label" v-bind="$attrs">
        <slot />
      </Button>
    </TooltipTrigger>
    <TooltipContent>
      <slot name="tooltip">{{ label }}</slot>
    </TooltipContent>
  </Tooltip>
</template>
