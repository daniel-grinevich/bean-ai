import { screen, waitFor } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { GpuLock as Lock } from '@/schemas/gpuLock'
import { useUiStore } from '@/stores/ui'
import { GPU_LOCK, MODELS } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import ChatComposer from './ChatComposer.vue'

const RUNNING = 'qwen3-14b-abliterated'
const CODER = 'qwen3-coder-30b'

const sent: string[] = []
const Host = defineComponent({
  setup: () => () =>
    h(TooltipProvider, null, () =>
      h(ChatComposer, {
        draftKey: 'new',
        streaming: false,
        onSend: (text: string) => sent.push(text),
      }),
    ),
})

let lock: Lock
const asked: unknown[] = []

beforeEach(() => {
  sent.length = asked.length = 0
  lock = { ...GPU_LOCK, model_id: RUNNING, switchable: [RUNNING, CODER] }
  server.use(
    http.get('/api/models', () =>
      HttpResponse.json({
        ...MODELS,
        models: [
          ...MODELS.models,
          {
            id: RUNNING,
            label: 'Qwen 14B',
            provider: 'vllm',
            available: lock.model_id === RUNNING,
          },
          { id: CODER, label: 'Coder', provider: 'vllm', available: lock.model_id === CODER },
        ],
      }),
    ),
    http.get('/api/gpu-lock', () => HttpResponse.json(lock)),
    http.post('/api/gpu-lock/switch', async ({ request }) => {
      asked.push(await request.json())
      lock = {
        ...lock,
        online: false,
        model_id: null,
        holder: { name: 'dev', is_you: true },
        seconds_left: 1800,
        switching: { model_id: CODER, seconds_left: 92 },
      }
      return HttpResponse.json(lock, { status: 202 })
    }),
  )
})

async function openPicker() {
  await renderWithApp(Host)
  await userEvent.click(await screen.findByRole('combobox', { name: 'Choose model' }))
  return screen.findByRole('option', { name: /Coder/ })
}

describe('switching models', () => {
  it('asks first, then holds the message until the model runs, or sends it to a cloud model', async () => {
    const coder = await openPicker()
    await waitFor(() => expect(coder).toHaveTextContent('switch, about 1 min'))
    await userEvent.click(coder)
    expect(asked).toEqual([])
    await userEvent.click(await screen.findByRole('button', { name: 'Switch model' }))

    expect(await screen.findByText(/Loading Coder/)).toBeInTheDocument()
    expect(screen.getByRole('timer', { name: 'Estimated time left' })).toHaveTextContent('1:32')
    expect(asked).toEqual([{ model_id: CODER }])

    await userEvent.type(screen.getByRole('textbox', { name: 'Message Bean' }), 'hi{Enter}')
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
    expect(sent).toEqual([])

    await userEvent.click(screen.getByRole('button', { name: 'Use Claude Sonnet 5 meanwhile' }))
    expect(screen.queryByText(/Loading Coder/)).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(sent).toEqual(['hi'])
  })

  it("can't switch while someone else has the GPUs", async () => {
    lock = { ...lock, holder: { name: 'alice', is_you: false }, seconds_left: 900 }
    const coder = await openPicker()
    await waitFor(() => expect(coder).toHaveTextContent('alice has the GPUs'))
    expect(coder).toHaveAttribute('data-disabled')
  })

  it('never moves a local chat to a cloud model by itself', async () => {
    lock = { ...lock, online: false, model_id: null, switchable: [] }
    await renderWithApp(Host)
    useUiStore().model = RUNNING
    expect(await screen.findByText("Qwen 14B isn't loaded")).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
  })
})
