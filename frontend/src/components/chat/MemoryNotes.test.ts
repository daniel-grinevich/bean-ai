import { screen, waitFor } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { useConversation } from '@/composables/useConversations'
import { CONVERSATION } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import MemoryNotes from './MemoryNotes.vue'

const FACT = 'The user is vegetarian.'
const NOTE_ID = '0b0ec1f0-6a5c-4a57-9e0c-0d6f3a1f7c11'

// The last reply of a chat, with one remembered fact. Returns how often the server was asked to forget it.
async function renderNote(status = 204) {
  let asked = 0
  const messages = CONVERSATION.messages.map((m) =>
    m.role === 'user' ? m : { ...m, memories: [{ id: NOTE_ID, content: FACT }] },
  )
  server.use(
    http.get('/api/conversations/:id', () => HttpResponse.json({ ...CONVERSATION, messages })),
    http.post(`/api/memories/${NOTE_ID}/decline`, () => {
      asked += 1
      return status === 204
        ? new HttpResponse(null, { status })
        : HttpResponse.json({ detail: 'Database unavailable' }, { status })
    }),
  )
  const Host = defineComponent({
    setup() {
      const conversation = useConversation(CONVERSATION.id)
      return () => {
        const message = conversation.data.value?.messages.at(-1)
        return message && h(MemoryNotes, { message })
      }
    },
  })
  await renderWithApp(Host, { route: `/c/${CONVERSATION.id}` })
  await userEvent.click(await screen.findByRole('button', { name: `Forget: ${FACT}` }))
  await waitFor(() => expect(asked).toBe(1))
}

describe('MemoryNotes', () => {
  it('shows what bean remembered until you make it forget', async () => {
    await renderNote()
    await waitFor(() => expect(screen.queryByText(`Remembered: ${FACT}`)).not.toBeInTheDocument())
  })

  it('stays when forgetting failed', async () => {
    await renderNote(503)
    await waitFor(() => expect(screen.getByRole('button')).toBeEnabled())
    expect(screen.getByText(`Remembered: ${FACT}`)).toBeInTheDocument()
  })
})
