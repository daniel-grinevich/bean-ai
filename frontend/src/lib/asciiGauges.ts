// The pieces of the GPU panel that are drawn in characters.

const CELL_ASPECT = 0.68
const BLADES = 5

// A fan seen from the front. `angle` is in radians.
export function drawFan(angle: number, rows: number): string {
  const cols = Math.round(rows / CELL_ASPECT)
  const radius = rows / 2
  const mark = (row: number, col: number) => {
    const x = (col + 0.5 - cols / 2) * CELL_ASPECT
    const y = row + 0.5 - rows / 2
    const far = Math.hypot(x, y) / radius
    if (far > 1) return ' '
    if (far < 0.24) return '@'
    // Blades that sweep back toward the rim.
    const blade = Math.cos(BLADES * (Math.atan2(y, x) - angle + far * 0.9))
    if (blade > 0.45) return '#'
    if (blade > -0.1) return '+'
    return '.'
  }
  return Array.from({ length: rows }, (_, row) =>
    Array.from({ length: cols }, (_, col) => mark(row, col)).join(''),
  ).join('\n')
}

// `ratio` is 0 to 1. Anything above zero shows at least one mark.
export function drawBar(ratio: number, width: number): { filled: string; empty: string } {
  const full = ratio > 0 ? Math.max(1, Math.round(Math.min(1, ratio) * width)) : 0
  return { filled: '#'.repeat(full), empty: '.'.repeat(width - full) }
}
