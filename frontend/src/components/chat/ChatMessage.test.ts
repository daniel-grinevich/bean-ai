import { screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { UiMessage } from '@/lib/types'
import { renderWithApp } from '@/test/render'
import ChatMessage from './ChatMessage.vue'

const failed: UiMessage = {
  id: 'r1',
  role: 'assistant',
  content: '',
  status: 'error',
  error: 'provider down',
}

const renderMessage = async (message: UiMessage, canRetry: boolean) => {
  let retried: string[] = []
  const Host = defineComponent({
    setup: () => () =>
      h(TooltipProvider, null, () =>
        h(ChatMessage, {
          message,
          canRetry,
          onRetry: (id: string) => (retried = [...retried, id]),
        }),
      ),
  })
  await renderWithApp(Host)
  return { retried: () => retried }
}

describe('ChatMessage', () => {
  it('shows a failed reply as an alert whose Retry emits the message id', async () => {
    const { retried } = await renderMessage(failed, true)
    expect(screen.getByRole('alert')).toHaveTextContent('provider down')
    await userEvent.click(screen.getByRole('button', { name: /retry/i }))
    expect(retried()).toEqual(['r1'])
  })

  it('hides Retry while another reply is streaming', async () => {
    await renderMessage(failed, false)
    expect(screen.queryByRole('button', { name: /retry/i })).not.toBeInTheDocument()
  })
})
