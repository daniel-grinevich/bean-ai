import { describe, expect, it } from 'vitest'
import { duneAt, FIELD, STARS, wrap } from './sky'

describe('sky', () => {
  it('keeps every star inside the repeating field, nearer layers moving more', () => {
    for (const { stars } of STARS)
      for (const s of stars) {
        expect(s.x).toBeLessThan(FIELD.width)
        expect(s.y).toBeLessThan(FIELD.height)
      }
    const depths = STARS.map((l) => l.depth)
    expect(depths).toEqual([...depths].sort((a, b) => a - b))
  })

  it('wraps in both directions', () => {
    expect(wrap(-1, 10)).toBe(9)
    expect(wrap(21, 10)).toBe(1)
  })

  it('has sky above the dunes', () => {
    for (let x = 0; x < 2000; x += 50) expect(duneAt(x, 1)).toBe(' ')
  })
})
