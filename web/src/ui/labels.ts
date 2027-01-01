export type Spot = { x: number; y: number; distance: number }

const WIDTH = 68 // px, the widest label and a small space
const HEIGHT = 28 // px

/**
 * Takes away the labels that would cover another one. The first spot always stays (the best drone),
 * then the nearest gate wins. null: the label is not in the picture.
 */
export function withoutOverlap(spots: (Spot | null)[]): (Spot | null)[] {
  const order = spots
    .map((_, i) => i)
    .sort((a, b) => (a === 0 ? -1 : b === 0 ? 1 : (spots[a]?.distance ?? Infinity) - (spots[b]?.distance ?? Infinity)))
  const shown: Spot[] = []
  const result: (Spot | null)[] = spots.map(() => null)
  for (const i of order) {
    const spot = spots[i]
    if (!spot || shown.some((s) => Math.abs(s.x - spot.x) < WIDTH && Math.abs(s.y - spot.y) < HEIGHT)) continue
    shown.push(spot)
    result[i] = spot
  }
  return result
}
