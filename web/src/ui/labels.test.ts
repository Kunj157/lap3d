import { describe, expect, it } from 'vitest'
import { withoutOverlap } from './labels'

const spot = (x: number, y: number, distance: number) => ({ x, y, distance })

describe('withoutOverlap', () => {
  it('keeps labels that do not touch', () => {
    const spots = [spot(0, 0, 9), spot(100, 0, 3), spot(0, 40, 5)]
    expect(withoutOverlap(spots)).toEqual(spots)
  })

  it('keeps the nearest of two gates at the same place', () => {
    const near = spot(310, 205, 4)
    expect(withoutOverlap([null, spot(300, 200, 12), near])).toEqual([null, null, near])
  })

  it('always keeps the best drone', () => {
    const ghost = spot(300, 200, 20)
    expect(withoutOverlap([ghost, spot(300, 200, 2)])).toEqual([ghost, null])
  })
})
