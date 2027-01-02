import { render, screen, waitFor } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { h, ref } from 'vue'
import ConfirmDialog from './ConfirmDialog.vue'

function renderDialog() {
  const target = ref<string | null>(null)
  const onConfirm = vi.fn()
  render({
    setup: () => () =>
      h(
        ConfirmDialog<string>,
        {
          confirmLabel: 'Delete',
          modelValue: target.value,
          'onUpdate:modelValue': (value: string | null) => (target.value = value),
          onConfirm,
        },
        {
          title: (slot: { target: string }) => `Delete ${slot.target}?`,
          default: (slot: { target: string }) => `${slot.target} will be gone.`,
        },
      ),
  })
  return { target, onConfirm }
}

describe('ConfirmDialog', () => {
  it('opens for a target and confirms with it, although closing clears the target first', async () => {
    const { target, onConfirm } = renderDialog()
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    target.value = 'Apple'
    expect(await screen.findByRole('alertdialog')).toHaveTextContent(
      'Delete Apple?Apple will be gone.',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(onConfirm).toHaveBeenCalledExactlyOnceWith('Apple')
    expect(target.value).toBeNull()
  })

  it('cancels without confirming', async () => {
    const { target, onConfirm } = renderDialog()
    target.value = 'Apple'
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
    expect(target.value).toBeNull()
    expect(onConfirm).not.toHaveBeenCalled()
  })
})
