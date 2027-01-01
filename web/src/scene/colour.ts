export type Rgb = [number, number, number]

const hex = (value: string): Rgb => [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16) / 255) as Rgb

/** Violet, pink, orange, pale yellow: the lightness rises from slow to fast, so it also reads without colour vision. */
const RAMP: Rgb[] = ['#6a3df0', '#d63fa8', '#ff8a4c', '#fff3a6'].map(hex)

/** The smallest and the largest speed of the scene, rounded out to whole m/s. */
export function speedDomain(speeds: Float32Array[]): [number, number] {
  let low = Infinity
  let high = -Infinity
  for (const values of speeds)
    for (const v of values) {
      if (v < low) low = v
      if (v > high) high = v
    }
  const lo = Math.floor(low)
  const hi = Math.ceil(high)
  return [lo, hi > lo ? hi : lo + 1]
}

export function speedRgb(value: number, [lo, hi]: [number, number]): Rgb {
  const t = Math.min(Math.max((value - lo) / (hi - lo), 0), 1) * (RAMP.length - 1)
  const i = Math.min(Math.floor(t), RAMP.length - 2)
  const w = t - i
  const [a, b] = [RAMP[i], RAMP[i + 1]]
  return [0, 1, 2].map((c) => a[c] + (b[c] - a[c]) * w) as Rgb
}

export const speedGradient = `linear-gradient(to right, ${RAMP.map((c) => `rgb(${c.map((v) => Math.round(v * 255)).join(' ')})`).join(', ')})`
