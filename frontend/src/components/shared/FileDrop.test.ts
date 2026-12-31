import { fireEvent, render, screen } from '@testing-library/vue'
import { describe, expect, it } from 'vitest'
import FileDrop from './FileDrop.vue'

const file = new File(['x'], 'menu.pdf')
const dragging = (types: string[], items = 1) => ({
  dataTransfer: { types, items: Array(items).fill({}), files: [file] },
})

describe('FileDrop', () => {
  it('fills the screen while files are dragged over, and hands them over on drop', async () => {
    const { emitted } = render(FileDrop)
    await fireEvent.dragOver(window, dragging(['Files'], 3))
    expect(screen.getByRole('status')).toHaveTextContent('Drop 3 files')
    await fireEvent.drop(window, dragging(['Files']))
    expect(emitted().files).toEqual([[[file]]])
  })

  it('leaves dragged text alone', async () => {
    render(FileDrop)
    await fireEvent.dragOver(window, dragging(['text/plain']))
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('says why when files are not welcome, and takes none', async () => {
    const { emitted } = render(FileDrop, { props: { blocked: 'No room' } })
    await fireEvent.dragOver(window, dragging(['Files']))
    expect(screen.getByRole('status')).toHaveTextContent('No room')
    await fireEvent.drop(window, dragging(['Files']))
    expect(emitted().files).toBeUndefined()
  })
})
