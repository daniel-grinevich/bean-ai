import { render, screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { h } from 'vue'
import AsyncState from './AsyncState.vue'

const slots = {
  default: ({ data }: { data: string[] }) => h('p', `items: ${data.join(',')}`),
  loading: () => h('p', 'loading'),
  empty: () => h('p', 'empty'),
}

const renderState = (props: { data?: string[]; loading?: boolean; error?: Error | null }) =>
  render(AsyncState, {
    props: { data: props.data, loading: props.loading ?? false, error: props.error ?? null },
    slots,
  })

describe('AsyncState', () => {
  it('shows the data', () => {
    renderState({ data: ['a', 'b'] })
    expect(screen.getByText('items: a,b')).toBeInTheDocument()
  })

  it('shows the empty slot for an empty list', () => {
    renderState({ data: [] })
    expect(screen.getByText('empty')).toBeInTheDocument()
  })

  it('shows the loading slot while loading without data', () => {
    renderState({ loading: true })
    expect(screen.getByText('loading')).toBeInTheDocument()
  })

  it('keeps showing data when a background refetch fails', () => {
    renderState({ data: ['a'], error: new Error('refetch failed') })
    expect(screen.getByText('items: a')).toBeInTheDocument()
    expect(screen.queryByText('refetch failed')).not.toBeInTheDocument()
  })

  it('shows the default error with a retry button that emits retry', async () => {
    const { emitted } = renderState({ error: new Error('boom') })
    expect(screen.getByRole('alert')).toHaveTextContent('boom')
    await userEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(emitted('retry')).toHaveLength(1)
  })

  it('renders nothing for a skipped query (no data, not loading, no error)', () => {
    const { container } = renderState({})
    expect(container.textContent).toBe('')
  })
})
