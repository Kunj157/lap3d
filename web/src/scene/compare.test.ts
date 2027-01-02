import { readFile } from 'node:fs/promises'
import { beforeAll, describe, expect, it } from 'vitest'
import { distanceAt, nearestToMedian, partDifferences, partDistances, partTimes, sumOfBestParts, timeAtPlace, timeDifference } from './compare'
import { decode, unzip, type Lap, type Scene } from './load'
import { between, placeAt } from './sample'

const RATE = 10

function lapWith(place: number[], gateTimes: number[]): Lap {
  const n = place.length
  return {
    flight: 'test',
    number: 1,
    start: 0,
    time: gateTimes[7],
    gateTimes,
    length: 0,
    topSpeed: 0,
    pilot: { maxLoad: 0, throttle: 0, margin: 0, marginGate: 1, stickTravel: 0 },
    causes: [],
    samples: n,
    position: new Float32Array(n * 3),
    rotation: new Float32Array(n * 4),
    speed: new Float32Array(n),
    place: Float32Array.from(place),
    sticks: new Float32Array(n * 4),
    load: new Float32Array(n),
  }
}

/** A lap that moves through the 7 places at a steady pace of one place per second. */
function steadyLap(pace = 1): Lap {
  const n = Math.round((7 * RATE) / pace) + 1
  const place = Array.from({ length: n }, (_, i) => Math.min((i / RATE) * pace, 7))
  const gateTimes = Array.from({ length: 8 }, (_, k) => k / pace)
  return lapWith(place, gateTimes)
}

let golden: Scene

beforeAll(async () => {
  const file = await readFile(new URL('./golden.scene', import.meta.url))
  golden = decode(await unzip(new Uint8Array(file).buffer))
})

describe('timeAtPlace', () => {
  it('returns the gate times exactly at the gates', () => {
    const lap = steadyLap(1)
    lap.gateTimes.forEach((t, k) => expect(timeAtPlace(lap, k, RATE)).toBe(t))
  })

  it('interpolates between the gates', () => {
    const lap = steadyLap(1)
    expect(timeAtPlace(lap, 2.5, RATE)).toBeCloseTo(2.5, 9)
    expect(timeAtPlace(lap, 6.25, RATE)).toBeCloseTo(6.25, 9)
  })

  it('never goes back along the lap', () => {
    const lap = golden.laps[0]
    let last = -Infinity
    for (let p = 0; p <= 7; p += 0.01) {
      const t = timeAtPlace(lap, p, golden.rate)
      expect(t).toBeGreaterThanOrEqual(last - 1e-9)
      last = t
    }
  })

  it('reads the real golden scene at every gate', () => {
    for (const lap of golden.laps)
      lap.gateTimes.forEach((t, k) => expect(timeAtPlace(lap, k, golden.rate)).toBe(t))
  })
})

describe('timeAtPlace near the gates', () => {
  it('has no step at a gate and never falls, in the real samples', () => {
    for (const lap of golden.laps) {
      for (let g = 1; g <= 7; g++) {
        const below = timeAtPlace(lap, g - 0.0001, golden.rate)
        const above = timeAtPlace(lap, g + 0.0001, golden.rate)
        expect(Math.abs(below - lap.gateTimes[g])).toBeLessThan(0.001)
        expect(Math.abs(above - lap.gateTimes[g])).toBeLessThan(0.001)
      }
      let last = -Infinity
      for (let p = 0; p <= 7; p += 0.0005) {
        const t = timeAtPlace(lap, p, golden.rate)
        expect(t).toBeGreaterThanOrEqual(last)
        last = t
      }
    }
  })

  it('takes the gate time as the anchor when a gate lies between two samples', () => {
    const lap = lapWith([0, 0.9, 1.1, 2, 3, 4, 5, 6, 7, 7], [0, 1.05, 2, 3, 4, 5, 6, 7])
    expect(timeAtPlace(lap, 1, RATE)).toBe(1.05)
    expect(timeAtPlace(lap, 0.95, RATE)).toBeCloseTo(0.1 + ((0.95 - 0.9) / (1 - 0.9)) * (1.05 - 0.1), 5)
  })

  it('ends at the lap time on the last sample, not after it', () => {
    // The samples are 0.1 s apart. The lap ends at 0.78 s, between the samples at 0.7 s and 0.8 s.
    const lap = lapWith([0, 1, 2, 3, 4, 5, 6, 6.5, 7, 7], [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.78])
    expect(timeAtPlace(lap, 6.75, RATE)).toBeCloseTo(0.74, 5)
    expect(timeAtPlace(lap, 7, RATE)).toBe(0.78)
  })
})

describe('timeDifference', () => {
  it('equals the difference of the gate times at each gate', () => {
    const [lap, other] = golden.laps
    for (let k = 0; k < 8; k++) {
      const expected = lap.gateTimes[k] - other.gateTimes[k]
      expect(timeDifference(lap, other, k, golden.rate)).toBe(expected)
    }
  })

  it('is zero for a lap against itself', () => {
    const lap = golden.laps[1]
    for (let p = 0; p <= 7; p += 0.25) expect(timeDifference(lap, lap, p, golden.rate)).toBe(0)
  })

  it('is positive where the lap is slower', () => {
    const fast = steadyLap(1)
    const slow = steadyLap(0.8)
    expect(timeDifference(slow, fast, 3.5, RATE)).toBeGreaterThan(0)
    expect(timeDifference(fast, slow, 3.5, RATE)).toBeLessThan(0)
  })
})

describe('parts', () => {
  it('gives seven part times that add up to the lap time', () => {
    const lap = golden.laps[0]
    const parts = partTimes(lap)
    expect(parts).toHaveLength(7)
    expect(parts.reduce((a, b) => a + b, 0)).toBeCloseTo(lap.time, 9)
  })

  it('compares each part with the best lap', () => {
    const [lap, best] = golden.laps
    const diffs = partDifferences(lap, best)
    const total = diffs.reduce((a, b) => a + b, 0)
    expect(total).toBeCloseTo(lap.time - best.time, 9)
  })

  it('adds the best parts up', () => {
    const sum = sumOfBestParts([{ time: 0.5 }, { time: 0.25 }])
    expect(sum).toBeCloseTo(0.75, 12)
  })
})

describe('between and placeAt', () => {
  it('holds the end samples outside the lap', () => {
    const lap = steadyLap(1)
    expect(between(lap, -1, RATE)).toEqual({ a: 0, b: 1, w: 0 })
    const end = between(lap, 999, RATE)
    expect(end.a).toBe(lap.samples - 1)
    expect(end.b).toBe(lap.samples - 1)
  })

  it('reads the place at a time', () => {
    const lap = steadyLap(1)
    expect(placeAt(lap, 3.25, RATE)).toBeCloseTo(3.25, 9)
  })
})

describe('nearestToMedian', () => {
  it('picks the lap closest to the median time', () => {
    expect(nearestToMedian([4.1, 4.5, 5.0])).toBe(1)
    expect(nearestToMedian([4.1, 4.3, 5.0, 4.4, 4.9])).toBe(3)
  })
})

describe('distanceAt', () => {
  it('finds the 5 cm between the second lap and its camera line, at each time and in each part', () => {
    const camera = golden.others.find((line) => line.kind === 'camera')!
    for (const time of [0, 1.234, golden.laps[1].time]) {
      expect(distanceAt(golden.laps[1], camera, time, golden.rate)).toBeCloseTo(0.05, 3)
    }
    for (const part of partDistances(golden.laps[1], camera, golden.rate)) expect(part).toBeCloseTo(0.05, 3)
  })
})
