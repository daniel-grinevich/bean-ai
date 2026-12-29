import { screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { CONVERSATION } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import App from './App.vue'

describe('App', () => {
  it('renders the shell: sidebar, header, the new-chat page and the composer', async () => {
    const { container } = await renderWithApp(App)
    expect(screen.getByRole('heading', { name: 'How can Bean help today?' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Message Bean' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: new RegExp(CONVERSATION.title) })).toBeVisible()
    const wrapper = container.querySelector<HTMLElement>('[data-slot="sidebar-wrapper"]')
    expect(wrapper?.style.getPropertyValue('--sidebar-width')).toBe('18rem')
  })

  it('collapses the sidebar from the header and remembers it', async () => {
    const { container } = await renderWithApp(App)
    await userEvent.click(screen.getByRole('button', { name: 'Toggle sidebar' }))
    expect(container.querySelector('[data-slot="sidebar"]')).toHaveAttribute(
      'data-state',
      'collapsed',
    )
    expect(localStorage.getItem('bean:sidebar-open')).toBe('false')
  })
})
