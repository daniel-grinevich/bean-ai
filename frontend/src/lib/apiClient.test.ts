import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { server } from '@/test/setup'
import { apiClient } from './apiClient'
import { ApiError } from './apiError'

describe('apiClient', () => {
  it('returns the parsed JSON body', async () => {
    await expect(apiClient('/api/health')).resolves.toEqual({
      status: 'ok',
      model: 'claude-sonnet-5',
    })
  })

  it('turns a FastAPI error into an ApiError with its detail and status', async () => {
    const err = await apiClient('/api/conversations/nope').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 404, message: 'Conversation not found' })
  })

  it('reports a network failure as status 0', async () => {
    server.use(http.get('/api/health', () => HttpResponse.error()))
    await expect(apiClient('/api/health')).rejects.toMatchObject({ name: 'ApiError', status: 0 })
  })

  it('resolves a 204 to undefined', async () => {
    const id = '0b7d5c1e-3f7a-4c2b-9a51-1d2e3f4a5b6c'
    await expect(
      apiClient(`/api/conversations/${id}`, { method: 'DELETE' }),
    ).resolves.toBeUndefined()
  })
})
