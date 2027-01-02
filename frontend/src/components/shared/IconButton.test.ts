import { render, screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { h, type VNode } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import IconButton from './IconButton.vue'

const renderButton = (attrs: Record<string, unknown> = {}, tooltip?: () => VNode) =>
  render({
    setup: () => () =>
      h(TooltipProvider, { delayDuration: 0 }, () =>
        h(IconButton, { label: 'Settings', ...attrs }, { default: () => h('svg'), tooltip }),
      ),
  })

describe('IconButton', () => {
  it('is a plain button named by its label, and passes attributes on', async () => {
    const onClick = vi.fn()
    renderButton({ onClick, class: 'rounded-full' })
    const button = screen.getByRole('button', { name: 'Settings' })
    expect(button).toHaveAttribute('type', 'button')
    expect(button).toHaveClass('rounded-full')
    await userEvent.click(button)
    expect(onClick).toHaveBeenCalledOnce()
  })

  it('can submit a form', () => {
    renderButton({ type: 'submit', disabled: true })
    const button = screen.getByRole('button', { name: 'Settings' })
    expect(button).toHaveAttribute('type', 'submit')
    expect(button).toBeDisabled()
  })

  it('shows the label as the tooltip, or the tooltip slot', async () => {
    const { unmount } = renderButton()
    await userEvent.tab()
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Settings')
    unmount()
    renderButton({}, () => h('span', 'Settings ⌘,'))
    await userEvent.tab()
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Settings ⌘,')
  })
})
