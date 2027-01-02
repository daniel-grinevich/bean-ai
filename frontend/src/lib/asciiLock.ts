// A padlock drawn in characters, with a key that goes in from below, turns, and lets the shackle
// go. Each character samples one point of the scene, like lib/asciiBean.ts.

export interface LockPose {
  // How far the shackle is up: 0 shut, 1 open.
  lift: number
  // How far the key is in: 0 out of sight, 1 all the way in.
  key: number
  // How far the key has turned, in radians.
  turn: number
}

export const SHUT: LockPose = { lift: 0, key: 0, turn: 0 }
export const OPEN: LockPose = { lift: 1, key: 0, turn: 0 }

const RAMP = '.:-=+*#%@'
const ROWS = 24
const COLS = 24
// A character is narrower than it is tall.
const CELL_ASPECT = 0.68

// Everything below is in rows, with x measured from the lock's middle.
const BODY = { top: 8, bottom: 17, half: 6.6, corner: 1.4 }
const SHACKLE = { outer: 4.7, inner: 2.9, top: 0.9, lift: 2.8 }
const KEY = { travel: 8, shaft: 0.62, bow: 2.3, hole: 1, bowAt: 21.2, tip: 13 }

const ease = (t: number) => t * t * (3 - 2 * t)
const span = (t: number, from: number, to: number) =>
  ease(Math.min(1, Math.max(0, (t - from) / (to - from))))
// Goes a little past 1 and comes back.
const spring = (t: number) => (t <= 0 ? 0 : 1 - Math.exp(-7 * t) * Math.cos(13 * t))

export const UNLOCK_SECONDS = 1.9
export const LOCK_SECONDS = 0.6

export function unlocking(seconds: number): LockPose {
  if (seconds >= UNLOCK_SECONDS) return OPEN
  return {
    key: span(seconds, 0, 0.5) - span(seconds, 1.45, UNLOCK_SECONDS),
    turn: Math.PI * span(seconds, 0.58, 0.95),
    lift: spring(seconds - 0.95),
  }
}

export function locking(seconds: number): LockPose {
  if (seconds >= LOCK_SECONDS) return SHUT
  // Falls faster and faster, then bounces once.
  const fall = Math.min(1, seconds / 0.2) ** 2
  const bounce =
    seconds < 0.2 ? 0 : 0.18 * Math.abs(Math.sin((seconds - 0.2) * 9)) * (LOCK_SECONDS - seconds)
  return { ...SHUT, lift: 1 - fall + bounce }
}

// Each part gives how bright a point is, 0 to 1, or null where it isn't.
function shackle(x: number, y: number, lift: number): number | null {
  const top = SHACKLE.top + (1 - lift) * SHACKLE.lift
  const centre = top + SHACKLE.outer
  const far = y < centre ? Math.hypot(x, y - centre) : Math.abs(x)
  if (far > SHACKLE.outer || far < SHACKLE.inner) return null
  // The right leg is the short one: it leaves the body when the lock opens.
  if (y > (x > 0 ? centre + 3 - 2.6 * lift : BODY.top + 1)) return null
  const across = (far - SHACKLE.inner) / (SHACKLE.outer - SHACKLE.inner)
  return 0.3 + 0.7 * Math.sin(Math.PI * (x < 0 ? 1 - across * 0.8 : 0.2 + across * 0.8))
}

function body(x: number, y: number): number | null {
  const dx = Math.max(0, Math.abs(x) - (BODY.half - BODY.corner))
  const middle = (BODY.top + BODY.bottom) / 2
  const dy = Math.max(0, Math.abs(y - middle) - ((BODY.bottom - BODY.top) / 2 - BODY.corner))
  if (Math.hypot(dx, dy) > BODY.corner) return null
  if (Math.abs(y - (BODY.top + 1.5)) < 0.5) return 0.25 // a band under the shackle
  // Round like a barrel, lit from the left.
  return 0.35 + 0.65 * Math.cos(((x / BODY.half + 0.35) * Math.PI) / 2.7)
}

function key(x: number, y: number, { key: depth, turn }: LockPose): number | null {
  if (depth <= 0) return null
  const up = y - (1 - depth) * KEY.travel
  // Turning around its long axis: seen from the front, it gets narrow and wide again.
  const facing = Math.cos(turn)
  const wide = x / (Math.sign(facing || 1) * Math.max(0.22, Math.abs(facing)))
  const bow = Math.hypot(wide, up - KEY.bowAt)
  if (bow < KEY.bow) return bow < KEY.hole ? null : 1
  if (up > KEY.bowAt || up < KEY.tip) return null
  if (Math.abs(x) < KEY.shaft) return 0.9
  const teeth = up < KEY.tip + 3.4 && Math.floor(up) % 2 === 0
  return teeth && wide > 0 && wide < 2 ? 0.8 : null
}

export function drawLock(pose: LockPose): string {
  const mark = (row: number, col: number) => {
    const x = (col + 0.5 - COLS / 2) * CELL_ASPECT
    const y = row + 0.5
    // The body hides whatever is inside it.
    const bright = body(x, y) ?? key(x, y, pose) ?? shackle(x, y, pose.lift)
    return bright === null ? ' ' : (RAMP[Math.round(bright * (RAMP.length - 1))] ?? '@')
  }
  return Array.from({ length: ROWS }, (_, row) =>
    Array.from({ length: COLS }, (_, col) => mark(row, col)).join(''),
  ).join('\n')
}
