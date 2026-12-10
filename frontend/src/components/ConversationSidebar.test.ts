import { screen, waitFor, within } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { SidebarProvider } from '@/components/ui/sidebar'
import { CONVERSATION } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import ConversationSidebar from './ConversationSidebar.vue'

// The sidebar reads its open state from SidebarProvider, as it does inside App.vue.
const inProvider = (open: boolean) =>
  defineComponent({
    setup: () => () => h(SidebarProvider, { open }, () => h(ConversationSidebar)),
  })

describe('ConversationSidebar', () => {
  it('lists the conversations, marking the open one as current', async () => {
    await renderWithApp(inProvider(true), { route: `/c/${CONVERSATION.id}` })
    const link = await screen.findByRole('link', { name: new RegExp(CONVERSATION.title) })
    expect(link).toHaveAttribute('href', `/c/${CONVERSATION.id}`)
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(link).toHaveAttribute('data-active', 'true')
  })

  it('says so when there are no conversations', async () => {
    server.use(http.get('/api/conversations', () => HttpResponse.json([])))
    await renderWithApp(inProvider(true))
    expect(await screen.findByText('No conversations yet.')).toBeInTheDocument()
  })

  it('shows the error and retries', async () => {
    let calls = 0
    server.use(
      http.get('/api/conversations', () => {
        calls += 1
        return calls === 1
          ? HttpResponse.json({ detail: 'database is down' }, { status: 503 })
          : HttpResponse.json([])
      }),
    )
    await renderWithApp(inProvider(true))
    expect(await screen.findByRole('alert')).toHaveTextContent('database is down')
    await userEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(await screen.findByText('No conversations yet.')).toBeInTheDocument()
  })

  it('deletes a conversation after confirming', async () => {
    let deleted: string | null = null
    server.use(
      http.delete('/api/conversations/:id', ({ params }) => {
        deleted = String(params.id)
        return new HttpResponse(null, { status: 204 })
      }),
    )
    await renderWithApp(inProvider(true))
    await userEvent.click(
      await screen.findByRole('button', { name: `Options for ${CONVERSATION.title}` }),
    )
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }))
    const dialog = await screen.findByRole('alertdialog')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(deleted).toBe(CONVERSATION.id))
  })

  it('takes a collapsed sidebar out of the tab order', async () => {
    const { container } = await renderWithApp(inProvider(false))
    await screen.findByRole('link', { name: new RegExp(CONVERSATION.title), hidden: true })
    expect(container.querySelector('[data-slot="sidebar-container"]')).toHaveAttribute('inert')
  })
})
