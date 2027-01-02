// The way of one lap as a function of time. It also answers a little before the start and after the end.
import * as THREE from 'three'
import type { Line } from '../scene/load'
import { between } from '../scene/sample'

const EDGE_SAMPLES = 4
const HEADING_STEP = 1 / 60 // s
const HEADING_SPREAD = 0.14 // s. A half turn then takes about 0.5 s and not one picture
const HEADING_EDGE = 0.6 // s before the start and after the end

export class Path {
  private readonly last: number
  private readonly qa = new THREE.Quaternion()
  private readonly qb = new THREE.Quaternion()
  private readonly step = new THREE.Vector3()
  private readonly headings: number[]

  constructor(
    readonly lap: Line,
    private readonly rate: number,
  ) {
    this.last = (lap.samples - 1) / rate
    this.headings = this.smoothHeadings()
  }

  private sample(k: number, out: THREE.Vector3) {
    return out.fromArray(this.lap.position, k * 3)
  }

  position(t: number, out = new THREE.Vector3()): THREE.Vector3 {
    const { a, b, w } = between(this.lap, t, this.rate)
    this.sample(a, out).lerp(this.sample(b, this.step), w)
    const outside = t < 0 ? t : Math.max(t - this.last, 0)
    if (outside) {
      // Straight on with the speed at the end of the data.
      const end = t < 0 ? 0 : this.lap.samples - 1 - EDGE_SAMPLES
      const from = this.sample(end, new THREE.Vector3())
      out.addScaledVector(this.sample(end + EDGE_SAMPLES, this.step).sub(from), (outside * this.rate) / EDGE_SAMPLES)
    }
    return out
  }

  /** The mean position around t, without the small shakes that a camera must not have. */
  smooth(t: number, window: number): THREE.Vector3 {
    const out = new THREE.Vector3()
    const one = new THREE.Vector3()
    const weights = [1, 2, 3, 2, 1]
    weights.forEach((weight, i) => out.addScaledVector(this.position(t + ((i - 2) / 4) * window, one), weight / 9))
    return out
  }

  /**
   * The direction of flight over the floor in radians, for a camera. It does not wrap at a full turn.
   * Where the drone dives back under a gate, the direction turns over quickly, so it is smoothed over the whole lap.
   */
  heading(t: number): number {
    const k = THREE.MathUtils.clamp((t + HEADING_EDGE) / HEADING_STEP, 0, this.headings.length - 1.001)
    const a = Math.floor(k)
    return THREE.MathUtils.lerp(this.headings[a], this.headings[a + 1], k - a)
  }

  private smoothHeadings(): number[] {
    const count = Math.ceil((this.last + 2 * HEADING_EDGE) / HEADING_STEP) + 1
    const raw: number[] = []
    for (let k = 0; k < count; k++) {
      const t = k * HEADING_STEP - HEADING_EDGE
      const way = this.smooth(t + 0.03, 0.05).sub(this.smooth(t - 0.03, 0.05))
      const angle = Math.atan2(way.y, way.x)
      const before = raw[k - 1] ?? angle
      raw.push(before + Math.atan2(Math.sin(angle - before), Math.cos(angle - before)))
    }
    const reach = Math.ceil((3 * HEADING_SPREAD) / HEADING_STEP)
    return raw.map((_, k) => {
      let [sum, total] = [0, 0]
      for (let d = -reach; d <= reach; d++) {
        const weight = Math.exp(-0.5 * ((d * HEADING_STEP) / HEADING_SPREAD) ** 2)
        sum += weight * raw[THREE.MathUtils.clamp(k + d, 0, count - 1)]
        total += weight
      }
      return sum / total
    })
  }

  rotation(t: number, out = new THREE.Quaternion()): THREE.Quaternion {
    const { a, b, w } = between(this.lap, t, this.rate)
    const r = this.lap.rotation
    this.qa.set(r[a * 4 + 1], r[a * 4 + 2], r[a * 4 + 3], r[a * 4])
    this.qb.set(r[b * 4 + 1], r[b * 4 + 2], r[b * 4 + 3], r[b * 4])
    return out.copy(this.qa).slerp(this.qb, w)
  }
}
