import { screen, within } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useUiStore } from '@/stores/ui'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import { defineComponent, h, type Component } from 'vue'
import AgentPicker from './AgentPicker.vue'
import ModelPicker from './ModelPicker.vue'

// Pickers live inside the app's TooltipProvider.
const inProvider = (picker: Component) =>
  defineComponent({ setup: () => () => h(TooltipProvider, null, () => h(picker)) })

describe('ModelPicker', () => {
  it('shows the server default, and saves the chosen model', async () => {
    await renderWithApp(inProvider(ModelPicker))
    const trigger = await screen.findByRole('combobox', { name: 'Choose model' })
    expect(trigger).toHaveTextContent('Claude Sonnet 5')

    await userEvent.click(trigger)
    const listbox = await screen.findByRole('listbox')
    expect(within(listbox).getByRole('option', { name: /GLM 5.3/ })).toHaveAttribute(
      'data-disabled',
    )
    await userEvent.click(within(listbox).getByRole('option', { name: 'Claude Opus 5.5' }))
    expect(useUiStore().model).toBe('claude-opus-5-5')
    expect(trigger).toHaveTextContent('Claude Opus 5.5')
  })

  it('says the models are unavailable when they fail to load, and retries', async () => {
    let calls = 0
    server.use(
      http.get('/api/models', () => {
        calls += 1
        return calls === 1
          ? HttpResponse.json({ detail: 'nope' }, { status: 500 })
          : HttpResponse.json({ default: 'm', models: [] })
      }),
    )
    await renderWithApp(inProvider(ModelPicker))
    await userEvent.click(await screen.findByRole('button', { name: /models unavailable/i }))
    expect(await screen.findByRole('combobox', { name: 'Choose model' })).toBeInTheDocument()
  })
})

describe('AgentPicker', () => {
  it('shows the agent name only in the trigger, and saves the choice', async () => {
    await renderWithApp(inProvider(AgentPicker))
    const trigger = await screen.findByRole('combobox', { name: 'Choose agent' })
    expect(trigger).toHaveTextContent('Bean')
    expect(trigger).not.toHaveTextContent('coffee-machine fleet')

    await userEvent.click(trigger)
    await userEvent.click(await screen.findByRole('option', { name: /Senior Dev Daniel/ }))
    expect(useUiStore().agent).toBe('senior-dev-daniel')
    expect(trigger).toHaveTextContent('Senior Dev Daniel')
  })
})
