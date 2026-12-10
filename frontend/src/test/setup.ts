import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/vue'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll } from 'vitest'
import { handlers, resetApi } from './handlers'

// Every request a test makes must match a handler; anything else fails the test.
export const server = setupServer(...handlers)

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterEach(() => {
  cleanup()
  server.resetHandlers()
  resetApi()
  localStorage.clear()
})
afterAll(() => server.close())
