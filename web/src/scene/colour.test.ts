import { describe, expect, it } from 'vitest'
import { speedDomain, speedRgb } from './colour'

describe('speedDomain', () => {
  it('runs from the smallest to the largest speed, rounded out to whole m/s', () => {
    expect(speedDomain([Float32Array.from([1.4, 9.2]), Float32Array.from([3])])).toEqual([1, 10])
  })

  it('keeps at least one m/s of range', () => {
    expect(speedDomain([Float32Array.from([4.2, 4.2])])).toEqual([4, 5])
  })
})

describe('speedRgb', () => {
  it('gives the ends of the ramp at the ends of the domain', () => {
    const slow = speedRgb(0, [0, 10])
    const fast = speedRgb(10, [0, 10])
    expect(slow[2]).toBeCloseTo(0xf0 / 255, 6)
    expect(fast[0]).toBeCloseTo(0xff / 255, 6)
  })

  it('clamps values outside the domain', () => {
    expect(speedRgb(-5, [0, 10])).toEqual(speedRgb(0, [0, 10]))
    expect(speedRgb(99, [0, 10])).toEqual(speedRgb(10, [0, 10]))
  })

  it('gets lighter as the speed rises', () => {
    const lum = (c: number[]) => c[0] + c[1] + c[2]
    expect(lum(speedRgb(2, [0, 10]))).toBeLessThan(lum(speedRgb(8, [0, 10])))
  })
})
