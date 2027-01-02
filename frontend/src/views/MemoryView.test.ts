import { screen, waitFor, within } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import App from '@/App.vue'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'

const TEA = { id: '0b0ec1f0-6a5c-4a57-9e0c-0d6f3a1f7c11', content: 'The user likes tea.' }
const PYTEST = { id: '3c1f5a52-3f0b-4a6e-8d1c-52c6f0a4b922', content: 'Tests run with pytest.' }

function memoryApi() {
  const stored = { user: [TEA], work: [PYTEST], declined: [] as (typeof TEA)[] }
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
