import { screen, waitFor, within } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import App from '@/App.vue'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'

const TEA = {
  id: '0b0ec1f0-6a5c-4a57-9e0c-0d6f3a1f7c11',
  content: 'The user likes tea.',
  earlier: [],
}
const PYTEST = { id: '3c1f5a52-3f0b-4a6e-8d1c-52c6f0a4b922', content: 'Tests run with pytest.' }

function memoryApi() {
  const stored = {
    user: [TEA],
    work: [PYTEST],
    declined: [] as (typeof TEA)[],
    expired: [] as (typeof TEA)[],
  }
  server.use(
    http.get('/api/memories', () => HttpResponse.json(stored)),
    http.post(`/api/memories/${TEA.id}/decline`, () => {
      stored.declined = stored.user.splice(0)
      return new HttpResponse(null, { status: 204 })
    }),
    http.delete('/api/memories/:id', ({ params }) => {
      stored.work = stored.work.filter((m) => m.id !== params.id)
      stored.declined = stored.declined.filter((m) => m.id !== params.id)
      return new HttpResponse(null, { status: 204 })
    }),
  )
}

describe('MemoryView', () => {
  it('opens from the account menu', async () => {
    memoryApi()
    await renderWithApp(App)
    await userEvent.click(await screen.findByRole('button', { name: 'Account and settings' }))
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Memory' }))
    expect(await screen.findByText(TEA.content)).toBeInTheDocument()
  })

  it('forgets a fact, then deletes it for good', async () => {
    memoryApi()
    await renderWithApp(App, { route: '/memory' })
    await userEvent.click(await screen.findByRole('button', { name: `Forget: ${TEA.content}` }))
    const forgotten = await screen.findByRole('region', { name: 'Forgotten' })
    await userEvent.click(within(forgotten).getByRole('button', { name: `Delete: ${TEA.content}` }))
    await waitFor(() => expect(screen.queryByText(TEA.content)).not.toBeInTheDocument())
    expect(screen.getByText(PYTEST.content)).toBeInTheDocument()
  })

  it('keeps the memory when deleting failed', async () => {
    memoryApi()
    server.use(
      http.delete('/api/memories/:id', () =>
        HttpResponse.json({ detail: 'Database unavailable' }, { status: 503 }),
      ),
    )
    await renderWithApp(App, { route: '/memory' })
    await userEvent.click(await screen.findByRole('button', { name: `Delete: ${PYTEST.content}` }))
    expect(await screen.findByText('Database unavailable')).toBeInTheDocument()
    expect(screen.getByText(PYTEST.content)).toBeInTheDocument()
  })

  const VEGAN = {
    id: '7a3a0f4e-5d0b-4c55-9d0e-3f1b0c7a2d10',
    content: 'The user is vegan.',
    earlier: [
      {
        content: 'The user is vegetarian.',
        reason: 'outdated',
        replaced_at: '2027-01-02T12:00:00.123456+00:00',
      },
    ],
  }

  function mergedApi(undo: () => Response) {
    const stored = { user: [VEGAN] as object[], work: [], declined: [], expired: [] }
    server.use(
      http.get('/api/memories', () => HttpResponse.json(stored)),
      http.post(`/api/memories/${VEGAN.id}/undo`, () => {
        const answer = undo()
        if (answer.ok) stored.user = [TEA]
        return answer
      }),
    )
  }

  async function undoMerge() {
    await renderWithApp(App, { route: '/memory' })
    await userEvent.click(
      await screen.findByRole('button', { name: `Earlier versions: ${VEGAN.content}` }),
    )
    expect(screen.getByText(/The user is vegetarian\. \(out of date, Jan 2, 2027\)/)).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: `Undo merge: ${VEGAN.content}` }))
  }

  it('shows what a fact said before, and undoes the merge', async () => {
    mergedApi(() => new HttpResponse(null, { status: 204 }))
    await undoMerge()
    expect(await screen.findByText(TEA.content)).toBeInTheDocument()
    expect(screen.queryByText(VEGAN.content)).not.toBeInTheDocument()
  })

  it('says why a merge could not be undone', async () => {
    mergedApi(() => HttpResponse.json({ detail: "There isn't enough room" }, { status: 409 }))
    await undoMerge()
    expect(await screen.findByText("There isn't enough room")).toBeInTheDocument()
    expect(screen.getByText(VEGAN.content)).toBeInTheDocument()
  })

  it('shows when facts end, and the ones that did', async () => {
    const trip = { ...TEA, content: 'The user is in Lisbon.', ends_on: '2099-01-08' }
    const old = { ...VEGAN, content: 'The user is in Porto.', ends_on: '2026-03-05' }
    server.use(
      http.get('/api/memories', () =>
        HttpResponse.json({ user: [trip], work: [], declined: [], expired: [old] }),
      ),
    )
    await renderWithApp(App, { route: '/memory' })
    expect(await screen.findByText('Until Jan 8, 2099')).toBeInTheDocument()
    const expired = screen.getByRole('region', { name: 'Expired' })
    expect(within(expired).getByText('Until Mar 5, 2026')).toBeInTheDocument()
    expect(within(expired).getByRole('button', { name: `Delete: ${old.content}` })).toBeEnabled()
    // Its history is there to read, but it isn't used, so there is nothing to undo.
    await userEvent.click(within(expired).getByRole('button', { name: /Earlier versions/ }))
    expect(within(expired).queryByRole('button', { name: /Undo/ })).not.toBeInTheDocument()
  })

  it('says when memory could not be loaded', async () => {
    server.use(
      http.get('/api/memories', () =>
        HttpResponse.json({ detail: 'Database unavailable' }, { status: 503 }),
      ),
    )
    await renderWithApp(App, { route: '/memory' })
    expect(await screen.findByText("Couldn't load memory")).toBeInTheDocument()
  })
})
