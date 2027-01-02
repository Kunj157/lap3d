import type { Lap } from '../scene/load'
import { between } from '../scene/sample'

const REACH = 44 // the stick moves from -44 to 44 in a box from -50 to 50
const ROLL = 0
const PITCH = 1
const YAW = 2
const THROTTLE = 3

/** Where a stick is in its box, x to the right and y down. Forward is up, and the throttle has its zero at the bottom. */
export function stickSpot(lap: Lap, time: number, rate: number, side: 'left' | 'right'): [string, string] {
  const { a, b, w } = between(lap, time, rate)
  const value = (k: number) => lap.sticks[a * 4 + k] * (1 - w) + lap.sticks[b * 4 + k] * w
  const [x, y] = side === 'left' ? [value(YAW), value(THROTTLE) * 2 - 1] : [value(ROLL), value(PITCH)]
  return [(x * REACH).toFixed(1), (-y * REACH).toFixed(1)]
}
