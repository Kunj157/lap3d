import { readFile } from 'node:fs/promises'
import * as THREE from 'three'
import { beforeAll, describe, expect, it } from 'vitest'
import { decode, unzip, type Scene } from '../scene/load'
import { chase, cockpit, side, wholeTrack } from './cameras'
import { Path } from './path'

let scene: Scene
let path: Path
const box = { min: new THREE.Vector3(-10, -4, 0.4), max: new THREE.Vector3(10, 4, 5) }

beforeAll(async () => {
  const file = await readFile(new URL('../scene/golden.scene', import.meta.url))
  scene = decode(await unzip(new Uint8Array(file).buffer))
  path = new Path(scene.laps[0], scene.rate)
})

const times = () => Array.from({ length: 200 }, (_, i) => (i / 199) * scene.laps[0].time)

describe('Path', () => {
  it('gives the samples at their times', () => {
    const at = path.position(50 / scene.rate)
    expect(at.x).toBeCloseTo(scene.laps[0].position[150], 5)
  })

  it('goes straight on before the start and after the end', () => {
    const before = path.position(-0.1)
    const start = path.position(0)
    expect(before.distanceTo(start)).toBeGreaterThan(1)
    expect(before.x).toBeLessThan(start.x) // gate 1 is flown along +x
    const end = scene.laps[0].time + 0.3
    expect(path.position(end).distanceTo(path.position(end - 0.1))).toBeGreaterThan(0.5)
  })
})

describe('chase', () => {
  it('stays near the drone, over the floor, and never jumps', () => {
    let last: THREE.Vector3 | null = null
    for (const t of times()) {
      const pose = chase(path, t, false)
      const distance = pose.position.distanceTo(path.position(t))
      expect(distance).toBeGreaterThan(0.5)
      expect(distance).toBeLessThan(2.5)
      expect(pose.position.z).toBeGreaterThan(0.15)
      if (last) expect(pose.position.distanceTo(last)).toBeLessThan(1.5)
      last = pose.position
    }
  })
})

describe('cockpit', () => {
  it('looks up against a drone that leans forward', () => {
    const t = 1
    const pose = cockpit(path, t, false)
    const look = pose.target.clone().sub(pose.position).normalize()
    // The golden drone leans 0.6 rad forward and the camera is turned up by the same angle.
    expect(look.z).toBeCloseTo(0, 3)
    expect(look.dot(pose.up)).toBeCloseTo(0, 6)
  })
})

describe('side', () => {
  it('stays beside the track', () => {
    for (const t of times()) expect(side(path, t, box, false).position.y).toBeLessThan(box.min.y - 1)
  })
})

describe('wholeTrack', () => {
  it.each([2, 1.2, 0.5])('shows all corners and uses the picture at the aspect %s', (aspect) => {
    const pose = wholeTrack(box, aspect)
    const camera = new THREE.PerspectiveCamera(pose.fov, aspect, 0.1, 200)
    camera.up.copy(pose.up)
    camera.position.copy(pose.position)
    camera.lookAt(pose.target)
    camera.updateMatrixWorld()
    let largest = 0
    for (let i = 0; i < 8; i++) {
      const corner = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : 0)
      const p = corner.project(camera)
      largest = Math.max(largest, Math.abs(p.x), Math.abs(p.y))
    }
    expect(largest).toBeLessThanOrEqual(0.97)
    expect(largest).toBeGreaterThan(0.9)
  })
})
