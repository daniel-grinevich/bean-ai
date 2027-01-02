import { afterEach, describe, expect, it } from 'vitest'
import { formatDay } from './formatDay'

const zone = process.env.TZ

describe('formatDay', () => {
  afterEach(() => {
    process.env.TZ = zone
  })

  it.each(['America/Los_Angeles', 'Pacific/Auckland'])('keeps the day in %s', (tz) => {
    process.env.TZ = tz
    expect(formatDay('2027-01-08')).toBe('Jan 8, 2027')
  })

  it('shows a moment in the local day', () => {
    process.env.TZ = 'America/Los_Angeles'
    expect(formatDay('2027-01-08T03:30:00+00:00')).toBe('Jan 7, 2027')
  })
})
