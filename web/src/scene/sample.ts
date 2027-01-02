import type { Line } from './load'

export type Between = { a: number; b: number; w: number }

/** The two samples around a time, and the weight of the second one. Times outside the lap stay at the end samples. */
export function between(lap: Line, seconds: number, rate: number): Between {
  const last = lap.samples - 1
  const at = Math.min(Math.max(seconds * rate, 0), last)
  const a = Math.floor(at)
  return { a, b: Math.min(a + 1, last), w: at - a }
}

export function placeAt(lap: Line, seconds: number, rate: number): number {
  const { a, b, w } = between(lap, seconds, rate)
  return lap.place[a] * (1 - w) + lap.place[b] * w
}
