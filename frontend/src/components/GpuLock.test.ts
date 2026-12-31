import { screen } from '@testing-library/vue'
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
    await userEvent.click(await screen.findByRole('button', { name: 'Take' }))
    expect(await screen.findByText('You have the GPUs')).toBeInTheDocument()
    expect(screen.getByRole('timer')).toHaveTextContent('30:00')
    await expect
      .poll(() => screen.getByRole('timer').textContent?.trim(), { timeout: 3000 })
      .toMatch(/^29:5\d$/)

    await userEvent.click(screen.getByRole('button', { name: 'Release' }))
    expect(await screen.findByText('GPUs free')).toBeInTheDocument()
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
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
