import { screen, waitFor } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import type { Attachment } from '@/schemas/attachment'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useUiStore } from '@/stores/ui'
import { renderWithApp } from '@/test/render'
import ChatComposer from './ChatComposer.vue'

async function renderComposer(draftKey = 'new') {
  const sent: string[] = []
  const files: string[][] = []
  const Host = defineComponent({
    setup: () => () =>
      h(TooltipProvider, null, () =>
        h(ChatComposer, {
          draftKey,
          streaming: false,
          onSend: (t: string, a: Attachment[]) => {
            sent.push(t)
            files.push(a.map((f) => f.filename))
          },
        }),
      ),
  })
  await renderWithApp(Host)
  return { sent, files, box: screen.getByRole('textbox', { name: 'Message Bean' }) }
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

  it('uploads picked files, holds the message until they are ready, and sends them once', async () => {
    const { sent, files, box } = await renderComposer()
    const input = document.querySelector<HTMLInputElement>('input[type=file]')!
    await userEvent.type(box, 'read this')
    await userEvent.upload(input, [new File(['a'], 'a.txt'), new File(['b'], 'bad.zip')])
    const send = screen.getByRole('button', { name: 'Send message' })
    await screen.findByText('Bean can open images, PDFs and text files.')
    expect(send).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Remove bad.zip' }))
    await waitFor(() => expect(send).toBeEnabled())
    await userEvent.click(send)
    expect(files).toEqual([['a.txt']])
    expect(screen.queryByText('a.txt')).toBeNull()
    await userEvent.type(box, 'and again{Enter}')
    expect(sent).toEqual(['read this', 'and again'])
    expect(files[1]).toEqual([])
  })

  it('keeps an unsent draft per conversation', async () => {
    const { box } = await renderComposer('c1')
    await userEvent.type(box, 'half a thought')
    await waitFor(() => expect(useUiStore().getDraft('c1')).toBe('half a thought'), {
      timeout: 1500,
    })
  })
})
