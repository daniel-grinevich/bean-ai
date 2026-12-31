import { screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { useUiStore } from '@/stores/ui'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import AccountMenu from './AccountMenu.vue'

describe('AccountMenu', () => {
  it('shows who is logged in, and opens the settings', async () => {
    await renderWithApp(AccountMenu)
    expect(await screen.findByText('dev@localhost')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Account and settings' }))
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Settings' }))
    expect(useUiStore().settingsOpen).toBe(true)
  })

  it('still offers the settings when the account fails to load', async () => {
    server.use(http.get('/api/me', () => HttpResponse.json({ detail: 'no' }, { status: 503 })))
    await renderWithApp(AccountMenu)
    expect(await screen.findByText('Account unavailable')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Account and settings' }))
    expect(await screen.findByRole('menuitem', { name: 'Settings' })).toBeInTheDocument()
  })
})
