import { render, screen } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import ExamplePrompts from './ExamplePrompts.vue'

it('picks an example prompt', async () => {
  const prompt = 'Which machines are offline?'
  const { emitted } = render(ExamplePrompts, { props: { prompts: [prompt] } })
  await userEvent.click(screen.getByRole('button', { name: prompt }))
  expect(emitted('pick')).toEqual([[prompt]])
})
