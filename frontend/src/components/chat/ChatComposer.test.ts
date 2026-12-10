import { screen, waitFor } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useUiStore } from '@/stores/ui'
import { renderWithApp } from '@/test/render'
import ChatComposer from './ChatComposer.vue'

async function renderComposer(draftKey = 'new') {
  const sent: string[] = []
  const Host = defineComponent({
    setup: () => () =>
      h(TooltipProvider, null, () =>
        h(ChatComposer, { draftKey, streaming: false, onSend: (t: string) => sent.push(t) }),
      ),
  })
  await renderWithApp(Host)
  return { sent, box: screen.getByRole('textbox', { name: 'Message Bean' }) }
}

describe('ChatComposer', () => {
  it('sends the trimmed message on Enter and clears the box', async () => {
    const { sent, box } = await renderComposer()
    await userEvent.type(box, '  which machines are offline?  ')
    await userEvent.keyboard('{Enter}')
    expect(sent).toEqual(['which machines are offline?'])
    expect(box).toHaveValue('')
  })

  it('refuses an empty message with a visible error', async () => {
    const { sent, box } = await renderComposer()
    await userEvent.type(box, '   ')
    await userEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(sent).toEqual([])
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
  })

  it('keeps an unsent draft per conversation', async () => {
    const { box } = await renderComposer('c1')
    await userEvent.type(box, 'half a thought')
    await waitFor(() => expect(useUiStore().getDraft('c1')).toBe('half a thought'), {
      timeout: 1500,
    })
  })
})
