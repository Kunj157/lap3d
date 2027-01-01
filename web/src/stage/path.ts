// The way of one lap as a function of time. It also answers a little before the start and after the end.
import * as THREE from 'three'
import type { Lap } from '../scene/load'
import { between } from '../scene/sample'

const EDGE_SAMPLES = 4

export class Path {
  private readonly last: number
  private readonly qa = new THREE.Quaternion()
  private readonly qb = new THREE.Quaternion()
  private readonly step = new THREE.Vector3()

  constructor(
    readonly lap: Lap,
    private readonly rate: number,
  ) {
    this.last = (lap.samples - 1) / rate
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

  rotation(t: number, out = new THREE.Quaternion()): THREE.Quaternion {
    const { a, b, w } = between(this.lap, t, this.rate)
    const r = this.lap.rotation
    this.qa.set(r[a * 4 + 1], r[a * 4 + 2], r[a * 4 + 3], r[a * 4])
    this.qb.set(r[b * 4 + 1], r[b * 4 + 2], r[b * 4 + 3], r[b * 4])
    return out.copy(this.qa).slerp(this.qb, w)
  }
}
