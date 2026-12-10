import { type BasicColorSchema, useColorMode } from '@vueuse/core'
import { computed } from 'vue'
import { useUiStore } from '@/stores/ui'

// Applies the theme preference to the page: the `dark` class on <html> (Tailwind's dark variant),
// following the OS when the preference is 'system'. Call once, from App.vue.
export function useThemeClass() {
  const ui = useUiStore()
  return useColorMode({
    // The preference lives in the ui store (key bean:theme); VueUse calls 'system' 'auto'.
    storageRef: computed<BasicColorSchema>({
      get: () => (ui.theme === 'system' ? 'auto' : ui.theme),
      set: (mode) => (ui.theme = mode === 'auto' ? 'system' : mode),
    }),
    modes: { light: '', dark: 'dark' },
    disableTransition: false,
  })
}
