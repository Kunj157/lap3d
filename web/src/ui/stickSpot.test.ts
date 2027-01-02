import { expect, it } from 'vitest'
import type { Lap } from '../scene/load'
import { stickSpot } from './stickSpot'

/** Two samples, 0.1 s apart: roll, pitch, yaw, throttle. */
const lap = { samples: 2, sticks: Float32Array.from([1, 1, -1, 0, 0, 0, 0, 1]) } as Lap

it('puts the yaw and the throttle in the left box, and the roll and the pitch in the right one', () => {
  expect(stickSpot(lap, 0, 10, 'left')).toEqual(['-44.0', '44.0']) // yaw to the left, no throttle
  expect(stickSpot(lap, 0, 10, 'right')).toEqual(['44.0', '-44.0']) // roll to the right, pitch to the front
})

it('moves between the samples', () => {
  expect(stickSpot(lap, 0.05, 10, 'left')).toEqual(['-22.0', '0.0'])
})
