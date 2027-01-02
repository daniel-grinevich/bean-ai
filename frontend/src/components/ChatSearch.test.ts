import { screen, waitFor } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { delay, http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import App from '@/App.vue'
import { CONVERSATION } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'

async function openSearch() {
  const app = await renderWithApp(App)
  await userEvent.click(await screen.findByRole('button', { name: /Search chats/ }))
  return { ...app, box: await screen.findByRole('textbox', { name: 'Search chats' }) }
}

describe('ChatSearch', () => {
  it('opens the message that matches', async () => {
    const position = CONVERSATION.messages.length - 1
    const word = CONVERSATION.messages[position]!.content.split(' ')[0]!
    const { box, router } = await openSearch()
    await userEvent.type(box, word)
    await waitFor(() => expect(screen.getByRole('option')).toHaveTextContent(CONVERSATION.title))
    await waitFor(() => expect(screen.getByRole('option')).toHaveAttribute('data-highlighted'))
    await userEvent.keyboard('{Enter}')
    await waitFor(() =>
      expect(router.currentRoute.value.fullPath).toBe(`/c/${CONVERSATION.id}#m${position}`),
    )
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('offers a new chat and the recent ones before you type', async () => {
    await openSearch()
    expect(await screen.findByRole('option', { name: 'New chat' })).toBeInTheDocument()
    expect(
      await screen.findByRole('option', { name: new RegExp(CONVERSATION.title) }),
    ).toBeInTheDocument()
  })

  it('holds a place for the results while the first search runs', async () => {
    server.use(
      http.post('/api/conversations/search', async () => {
        await delay(100)
        return HttpResponse.json([])
      }),
    )
    const { box } = await openSearch()
    await userEvent.type(box, 'zzz')
    expect(screen.getByLabelText('Searching')).toBeInTheDocument()
    expect(await screen.findByText('No chat mentions “zzz”.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Searching')).not.toBeInTheDocument()
  })

  it('says when nothing matches, and when the search fails', async () => {
    const { box } = await openSearch()
    await userEvent.type(box, 'zzz')
    expect(await screen.findByText('No chat mentions “zzz”.')).toBeInTheDocument()
    server.use(
      http.post('/api/conversations/search', () =>
        HttpResponse.json({ detail: 'Database unavailable' }, { status: 503 }),
      ),
    )
    await userEvent.type(box, 'y')
    expect(await screen.findByText('Database unavailable')).toBeInTheDocument()
  })
})
