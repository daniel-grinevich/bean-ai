import { describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { useUiStore } from '@/stores/ui'
import { renderWithApp } from '@/test/render'
import { useThemeClass } from './useThemeClass'

describe('useThemeClass', () => {
  it('puts the dark class on <html> for the dark preference, and keeps the stored value', async () => {
    localStorage.setItem('bean:theme', 'dark')
    const Host = defineComponent({
      setup() {
        useThemeClass()
        return () => h('div')
      },
    })
    await renderWithApp(Host)
    await nextTick()
    expect(document.documentElement).toHaveClass('dark')

    const ui = useUiStore()
    ui.theme = 'light'
    await nextTick()
    expect(document.documentElement).not.toHaveClass('dark')
    expect(localStorage.getItem('bean:theme')).toBe('light')
  })
})
