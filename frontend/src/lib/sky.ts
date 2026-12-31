// The stars and dunes behind the app, as characters at positions on the page. Pure: the
// components in components/sky draw them.

export interface Star {
  x: number
  y: number
  glyph: string
}
export interface StarLayer {
  // How far it moves for each pixel of travel: far stars barely do.
  depth: number
  fontSize: number
  alpha: number
  stars: Star[]
}

// The field repeats in both directions with this period, in px.
export const FIELD = { width: 1100, height: 900 }

// The same sky every time (mulberry32), so both halves of the screen agree on it.
function random(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function layer(
  seed: number,
  count: number,
  glyphs: string,
  look: Omit<StarLayer, 'stars'>,
): StarLayer {
  const next = random(seed)
  const stars = Array.from({ length: count }, () => ({
    x: next() * FIELD.width,
    y: next() * FIELD.height,
    glyph: glyphs[Math.floor(next() * glyphs.length)] ?? '.',
  }))
  return { ...look, stars }
}

export const STARS: StarLayer[] = [
  layer(7, 110, '...·', { depth: 0.12, fontSize: 10, alpha: 0.5 }),
  layer(21, 42, '·:+', { depth: 0.35, fontSize: 11, alpha: 0.7 }),
  layer(63, 14, '+*', { depth: 0.8, fontSize: 15, alpha: 0.95 }),
]

export const wrap = (value: number, size: number) => ((value % size) + size) % size

// Dunes: three ridges, the nearest last. `x` is in px across the page; the result is the height
// of the crest as a share of the dunes' height.
const RIDGES = [
  { base: 0.72, swell: 0.2, length: 610, phase: 0.6 },
  { base: 0.46, swell: 0.2, length: 830, phase: 2.9 },
  { base: 0.2, swell: 0.17, length: 1090, phase: 4.4 },
]
const crest = (r: (typeof RIDGES)[number], x: number) => {
  const a = (x / r.length) * 2 * Math.PI + r.phase
  // Skewed waves: a long windward slope and a short, steep lee side, like real dunes.
  return (
    r.base + r.swell * Math.sin(a + 0.55 * Math.sin(a)) * 0.8 + r.swell * 0.2 * Math.sin(a * 2.3)
  )
}

const SAND = ' .,:-=+*#'

// Grain, so the shading blends from one character to the next instead of forming steps.
const grain = (x: number, y: number) => {
  const n = Math.sin(x * 12.9898 + y * 78.233) * 43758.5453
  return n - Math.floor(n)
}

// The character at (x px, `height` as a share from the bottom), or a space for sky.
export function duneAt(x: number, height: number): string {
  for (let i = RIDGES.length - 1; i >= 0; i--) {
    const ridge = RIDGES[i]
    if (!ridge) continue
    const below = crest(ridge, x) - height
    if (below < 0) continue
    // Light comes from the left: the long rising slopes catch it, the lee sides are in shadow.
    const slope = (crest(ridge, x + 8) - crest(ridge, x - 8)) * 45
    const lit = 0.5 + 0.5 * Math.tanh(slope * 2)
    const shade = (0.12 + 0.8 * lit) * Math.exp(-below * 4.5) + (grain(x, height) - 0.5) * 0.13
    const level = Math.max(0, Math.min(SAND.length - 1, Math.round(shade * SAND.length)))
    return SAND[level] ?? ' '
  }
  return ' '
}
