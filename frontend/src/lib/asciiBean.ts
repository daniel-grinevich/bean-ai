// A coffee bean drawn in characters: an ellipsoid with an S-shaped groove down its flat side, lit
// from the top left. Each character is one ray straight into the scene.

type Vec = [number, number, number]

// Light to dense. The shaded side never goes empty, so the outline stays whole.
const RAMP = '.:-=+*#%@'
const RADII: Vec = [0.74, 1, 0.55]
const LEAN = 0.5 // to the right, in radians: the same way as the logo
const NOD = 0.18 // the top tips toward us
const LIGHT: Vec = [-0.5, 0.55, 0.67]
// A character is narrower than it is tall; this keeps the bean's proportions.
const CELL_ASPECT = 0.68
const HALF_HEIGHT = 1.04
// Where the groove's slope begins to darken, measured from its edge.
const LIP = 0.13

function turn(a: number, b: number, angle: number): [number, number] {
  const [cos, sin] = [Math.cos(angle), Math.sin(angle)]
  return [a * cos - b * sin, a * sin + b * cos]
}

// `spin` is the turn around the bean's long axis, in radians. The groove faces us around -0.4 and
// is out of sight past about 1 either way. `rows` is how many lines tall the drawing is.
export function drawBean(spin: number, rows: number): string {
  const cols = Math.round(rows * 1.2)
  const cellHeight = (2 * HALF_HEIGHT) / rows
  const cellWidth = cellHeight * CELL_ASPECT

  // Into the bean's own space: undo the lean, then the nod, then the spin.
  const toBean = ([x, y, z]: Vec): Vec => {
    const [x1, y1] = turn(x, y, LEAN)
    const [y2, z1] = turn(y1, z, -NOD)
    const [x2, z2] = turn(x1, z1, spin)
    return [x2, y2, z2]
  }
  const [rx, ry, rz] = RADII
  const dir = toBean([0, 0, 1])
  const light = toBean(LIGHT)
  const a = (dir[0] / rx) ** 2 + (dir[1] / ry) ** 2 + (dir[2] / rz) ** 2

  function cell(row: number, col: number): string {
    const o = toBean([
      (col + 0.5 - cols / 2) * cellWidth,
      HALF_HEIGHT - (row + 0.5) * cellHeight,
      0,
    ])
    const b = (o[0] * dir[0]) / rx ** 2 + (o[1] * dir[1]) / ry ** 2 + (o[2] * dir[2]) / rz ** 2
    const c = (o[0] / rx) ** 2 + (o[1] / ry) ** 2 + (o[2] / rz) ** 2 - 1
    const hit = b * b - a * c
    if (hit < 0) return ' '

    const t = (-b + Math.sqrt(hit)) / a // the side facing us
    const p: Vec = [o[0] + t * dir[0], o[1] + t * dir[1], o[2] + t * dir[2]]
    const n: Vec = [p[0] / rx ** 2, p[1] / ry ** 2, p[2] / rz ** 2]
    let lit = Math.max(0, (n[0] * light[0] + n[1] * light[1] + n[2] * light[2]) / Math.hypot(...n))

    if (p[2] > 0) {
      // Narrower toward the tips, but never thinner than a character or a small bean loses it.
      const groove = Math.max(
        0.02 + 0.085 * Math.sqrt(Math.max(0, 1 - 0.9 * p[1] ** 2)),
        cellWidth * 0.6,
      )
      const past = Math.abs(p[0] - 0.16 * Math.sin(p[1] * 3.1)) - groove
      if (past < 0) return ' '
      if (past < LIP) lit *= 0.45 + (0.55 * past) / LIP
    }
    return RAMP[Math.round((0.12 + 0.88 * lit) * (RAMP.length - 1))] ?? ' '
  }

  return Array.from({ length: rows }, (_, row) =>
    Array.from({ length: cols }, (_, col) => cell(row, col)).join(''),
  ).join('\n')
}
