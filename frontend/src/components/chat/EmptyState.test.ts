import { render, screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import EmptyState from './EmptyState.vue'

describe('EmptyState', () => {
  it('picks an example prompt', async () => {
    const { emitted } = render(EmptyState)
    await userEvent.click(screen.getByRole('button', { name: /which machines are offline/i }))
    expect(emitted('pick')).toEqual([['Which machines are offline?']])
  })
})
