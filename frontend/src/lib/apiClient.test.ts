import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import * as z from 'zod/mini'
import { health } from '@/schemas/health'
import { CONVERSATION } from '@/test/fixtures'
import { server } from '@/test/setup'
import { apiClient } from './apiClient'
import { ApiError } from './apiError'

describe('apiClient', () => {
  it('returns the body parsed with the schema', async () => {
    await expect(apiClient('/api/health', health)).resolves.toEqual({
      status: 'ok',
      model: 'claude-sonnet-5',
    })
  })

  it('rejects a body that does not match the schema with an ApiError', async () => {
    server.use(http.get('/api/health', () => HttpResponse.json({ status: 42 })))
    const err = await apiClient('/api/health', health).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 200, message: expect.stringContaining('unexpected') })
  })

  it('turns a FastAPI error into an ApiError with its detail and status', async () => {
    const err = await apiClient('/api/conversations/nope', z.unknown()).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 404, message: 'Conversation not found' })
  })

  it('joins the messages of a FastAPI validation error', async () => {
    server.use(
      http.get('/api/health', () =>
        HttpResponse.json(
          { detail: [{ msg: 'field required', loc: ['body'] }, { msg: 'too long' }] },
          { status: 422 },
        ),
      ),
    )
    await expect(apiClient('/api/health', health)).rejects.toMatchObject({
      status: 422,
      message: 'field required; too long',
    })
  })

  it('reports a network failure as status 0', async () => {
    server.use(http.get('/api/health', () => HttpResponse.error()))
    await expect(apiClient('/api/health', health)).rejects.toMatchObject({
      name: 'ApiError',
      status: 0,
    })
  })

  it('parses a 204 as undefined', async () => {
    await expect(
      apiClient(`/api/conversations/${CONVERSATION.id}`, z.undefined(), { method: 'DELETE' }),
    ).resolves.toBeUndefined()
  })
})
