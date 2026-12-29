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
  it('saves the chosen theme and Enter behaviour', async () => {
    const ui = await openSettings()
    await userEvent.click(screen.getByRole('radio', { name: 'Dark' }))
    await userEvent.click(screen.getByRole('switch', { name: /enter sends the message/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(ui.theme).toBe('dark')
    expect(ui.enterToSend).toBe(false)
    expect(ui.settingsOpen).toBe(false)
  })

  it('discards changes on Cancel', async () => {
    const ui = await openSettings()
    await userEvent.click(screen.getByRole('radio', { name: 'Light' }))
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(ui.theme).toBe('system')
  })

  it('falls back to the system theme when the stored value is not a theme', async () => {
    localStorage.setItem('bean:theme', 'purple')
    const ui = await openSettings()
    expect(ui.theme).toBe('system')
  })
})
