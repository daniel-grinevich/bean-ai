import { screen, within } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { GPU_LOCK } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'
import GpuLock from './GpuLock.vue'

const Host = defineComponent({ setup: () => () => h(TooltipProvider, null, () => h(GpuLock)) })

describe('GpuLock', () => {
  it('takes the lock, counts down, and releases it', async () => {
    await renderWithApp(Host)
    await userEvent.click(await screen.findByRole('button', { name: /GPUs free/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Take' }))
    expect(await screen.findAllByText('You have the GPUs')).not.toHaveLength(0)
    expect(screen.getByRole('timer')).toHaveTextContent('30:00')
    await expect
      .poll(() => screen.getByRole('timer').textContent?.trim(), { timeout: 3000 })
      .toMatch(/^29:5\d$/)

    await userEvent.click(screen.getByRole('button', { name: 'Release' }))
    expect(await screen.findAllByText('GPUs free')).not.toHaveLength(0)
    expect(screen.queryByRole('timer')).not.toBeInTheDocument()
  })

  it("shows someone else's lock without a button", async () => {
    const holder = { name: 'alice', is_you: false }
    server.use(
      http.get('/api/gpu-lock', () => HttpResponse.json({ ...GPU_LOCK, holder, seconds_left: 65 })),
    )
    await renderWithApp(Host)
    expect(await screen.findByText('alice has the GPUs')).toBeInTheDocument()
    expect(screen.getByRole('timer')).toHaveTextContent('1:05')
    await userEvent.click(screen.getByRole('button', { name: /alice has the GPUs/ }))
    expect(await screen.findByText('You can still chat with it.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^(take|release)$/i })).not.toBeInTheDocument()
  })

  it('opens a panel with the lock and the readings', async () => {
    await renderWithApp(Host)
    await userEvent.click(await screen.findByRole('button', { name: /GPUs free/ }))
    const panel = within(await screen.findByRole('dialog'))
    expect(await panel.findByText('75')).toBeInTheDocument()
    expect(panel.getByText('84°C')).toHaveClass('text-destructive')
    expect(panel.getByRole('button', { name: 'Take' })).toBeInTheDocument()
  })

  it('says why there are no readings', async () => {
    const detail = "The GPU readings aren't answering."
    server.use(http.get('/api/gpu-stats', () => HttpResponse.json({ detail }, { status: 503 })))
    await renderWithApp(Host)
    await userEvent.click(await screen.findByRole('button', { name: /GPUs free/ }))
    expect(await screen.findByText(detail)).toBeInTheDocument()
  })
})
