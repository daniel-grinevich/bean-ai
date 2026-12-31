const UNITS = [
  ['y', 365 * 24 * 3600],
  ['w', 7 * 24 * 3600],
  ['d', 24 * 3600],
  ['h', 3600],
  ['m', 60],
] as const

// How long ago, as short as it gets: 5m, 3h, 2d. Under a minute (or a clock that's ahead): now.
export function shortAge(iso: string, now = Date.now()): string {
  const seconds = (now - new Date(iso).getTime()) / 1000
  for (const [unit, size] of UNITS) {
    if (seconds >= size) return `${Math.floor(seconds / size)}${unit}`
  }
  return 'now'
}
