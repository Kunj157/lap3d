import type { Line } from './load'
import { between as sampleAt } from './sample'

/** The track has 7 gates. Place 0 is the first gate, place 7 the end of the lap. */
export const GATES = 7

/** Seconds from the start of the lap to the moment it is at this place. Place is 0 to 7. */
export function timeAtPlace(lap: Line, place: number, rate: number): number {
  const at = Math.min(Math.max(place, 0), GATES)
  if (Number.isInteger(at)) return lap.gateTimes[at]
  const last = lap.samples - 1
  let lo = 0
  let hi = last
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (lap.place[mid] < at) lo = mid + 1
    else hi = mid
  }
  if (lo === 0) return 0
  const a = lo - 1
  const p0 = lap.place[a]
  const p1 = lap.place[lo]
  const left: Knot = [p0, Number.isInteger(p0) ? lap.gateTimes[p0] : a / rate]
  const right: Knot = [p1, Number.isInteger(p1) ? lap.gateTimes[p1] : lo / rate]
  const gate = Math.floor(p0) + 1
  if (gate < p1) {
    const mid: Knot = [gate, lap.gateTimes[gate]]
    return at <= gate ? between(at, left, mid) : between(at, mid, right)
  }
  return between(at, left, right)
}

type Knot = [place: number, time: number]

function between(at: number, a: Knot, b: Knot): number {
  return a[1] + ((at - a[0]) / (b[0] - a[0])) * (b[1] - a[1])
}

/** Positive means the lap is slower than the other lap at this place. */
export function timeDifference(lap: Line, other: Line, place: number, rate: number): number {
  return timeAtPlace(lap, place, rate) - timeAtPlace(other, place, rate)
}

/** Metres between two lines at the same time from the start. */
export function distanceAt(lap: Line, other: Line, seconds: number, rate: number): number {
  const at = (line: Line, axis: number) => {
    const { a, b, w } = sampleAt(line, seconds, rate)
    return line.position[a * 3 + axis] * (1 - w) + line.position[b * 3 + axis] * w
  }
  return Math.hypot(...[0, 1, 2].map((axis) => at(lap, axis) - at(other, axis)))
}

/** The seven part times of a lap: part k runs from gate k to the next gate. */
export function partTimes(lap: Line): number[] {
  return lap.gateTimes.slice(1).map((t, k) => t - lap.gateTimes[k])
}

/** The part times of one lap against the best lap. Positive means slower. */
export function partDifferences(lap: Line, best: Line): number[] {
  const mine = partTimes(lap)
  const theirs = partTimes(best)
  return mine.map((t, k) => t - theirs[k])
}

export function sumOfBestParts(bestParts: { time: number }[]): number {
  return bestParts.reduce((sum, part) => sum + part.time, 0)
}

/** The index of the lap whose time is closest to the median lap time. Ties go to the earlier lap. */
export function nearestToMedian(times: number[]): number {
  const sorted = [...times].sort((a, b) => a - b)
  const mid = sorted.length >> 1
  const median = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2
  let best = 0
  times.forEach((t, i) => {
    if (Math.abs(t - median) < Math.abs(times[best] - median)) best = i
  })
  return best
}

/** The median distance between two lines in each of the seven parts of the lap, in metres. */
export function partDistances(lap: Line, other: Line, rate: number): number[] {
  return partTimes(lap).map((time, k) => {
    const steps = Math.max(Math.round(time * rate), 1)
    const values = Array.from({ length: steps + 1 }, (_, i) =>
      distanceAt(lap, other, lap.gateTimes[k] + (i / steps) * time, rate),
    )
    return values.sort((a, b) => a - b)[steps >> 1]
  })
}
