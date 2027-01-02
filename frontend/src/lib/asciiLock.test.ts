import { describe, expect, it } from 'vitest'
import { drawBar } from './asciiGauges'
import { drawLock, LOCK_SECONDS, locking, OPEN, SHUT, UNLOCK_SECONDS, unlocking } from './asciiLock'

const marks = (picture: string, fromRow: number) =>
  picture.split('\n').slice(fromRow).join('').replaceAll(' ', '').length

describe('asciiLock', () => {
  it('starts and ends where it stands still', () => {
    expect(drawLock(unlocking(0))).toBe(drawLock(SHUT))
    expect(drawLock(unlocking(UNLOCK_SECONDS))).toBe(drawLock(OPEN))
    expect(drawLock(locking(0))).toBe(drawLock(OPEN))
    expect(drawLock(locking(LOCK_SECONDS))).toBe(drawLock(SHUT))
  })

  it('puts the key in and turns it before the shackle goes up', () => {
    const keyIn = unlocking(0.55)
    expect([keyIn.key, keyIn.turn, keyIn.lift]).toEqual([1, 0, 0])
    const turned = unlocking(0.95)
    expect([turned.turn, turned.lift]).toEqual([Math.PI, 0])
    expect(marks(drawLock(keyIn), 17)).toBeGreaterThan(0)
    expect(marks(drawLock(SHUT), 17)).toBe(0)
  })
})

describe('asciiGauges', () => {
  it('fills a bar, and always shows something above zero', () => {
    expect(drawBar(0, 4)).toEqual({ filled: '', empty: '....' })
    expect(drawBar(0.01, 4)).toEqual({ filled: '#', empty: '...' })
    expect(drawBar(2, 4)).toEqual({ filled: '####', empty: '' })
  })
})
