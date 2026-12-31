import { expect, it } from 'vitest'
import { shortAge } from './shortAge'

it('shows the largest whole unit', () => {
  const now = Date.parse('2026-12-30T12:00:00Z')
  expect(shortAge('2026-12-30T12:00:05Z', now)).toBe('now')
  expect(shortAge('2026-12-30T11:55:00Z', now)).toBe('5m')
  expect(shortAge('2026-12-30T09:00:00Z', now)).toBe('3h')
  expect(shortAge('2026-12-28T11:00:00Z', now)).toBe('2d')
})
