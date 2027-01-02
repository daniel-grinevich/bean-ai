import { screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { useUiStore } from '@/stores/ui'
import { renderWithApp } from '@/test/render'
import SettingsDialog from './SettingsDialog.vue'

async function openSettings() {
  await renderWithApp(SettingsDialog)
  const ui = useUiStore()
  ui.settingsOpen = true
  await screen.findByRole('dialog', { name: 'Settings' })
  return ui
}

describe('SettingsDialog', () => {
  it('applies a theme right away, under Appearance', async () => {
    const ui = await openSettings()
    expect(screen.getByRole('tab', { name: 'Appearance' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('radio', { name: 'System' })).toBeChecked()
    await userEvent.click(screen.getByRole('radio', { name: 'Dark' }))
    expect(ui.theme).toBe('dark')
    expect(ui.settingsOpen).toBe(true)
  })

  it('has the Enter behaviour under Chat', async () => {
    const ui = await openSettings()
    await userEvent.click(screen.getByRole('tab', { name: 'Chat' }))
    await userEvent.click(screen.getByRole('switch', { name: /enter sends the message/i }))
    expect(ui.enterToSend).toBe(false)
  })

  it('falls back to the system theme when the stored value is not a theme', async () => {
    localStorage.setItem('bean:theme', 'purple')
    const ui = await openSettings()
    expect(ui.theme).toBe('system')
  })
})
