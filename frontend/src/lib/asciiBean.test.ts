import { describe, expect, it } from 'vitest'
import { drawBean } from './asciiBean'

// Gaps inside a line, between two marks: that is the groove.
const linesWithGroove = (bean: string) =>
  bean.split('\n').filter((line) => /\S\s+\S/.test(line)).length

describe('drawBean', () => {
  it('is as tall as asked, and shows the groove only on the side that has it', () => {
    expect(drawBean(-0.4, 25).split('\n')).toHaveLength(25)
    expect(linesWithGroove(drawBean(-0.4, 25))).toBeGreaterThan(18)
    expect(linesWithGroove(drawBean(Math.PI - 0.4, 25))).toBe(0)
  })

  it('still has its groove when it is small', () => {
    expect(linesWithGroove(drawBean(-0.4, 9))).toBeGreaterThan(4)
  })
})
