import { readFile } from 'node:fs/promises'
import { beforeAll, describe, expect, it } from 'vitest'
import golden from './golden.json'
import { asSeen, decode, unzip, type Scene } from './load'

let scene: Scene

beforeAll(async () => {
  const file = await readFile(new URL('./golden.scene', import.meta.url))
  scene = decode(await unzip(new Uint8Array(file).buffer))
})

describe('decode', () => {
  it('reads the same numbers as Python', () => {
    expect(scene.laps.map((lap) => lap.samples)).toEqual(golden.laps)
    for (const pick of golden.picks) {
      const lap = scene.laps[pick.lap]
      const k = pick.sample
      pick.position.forEach((v, i) => expect(lap.position[k * 3 + i]).toBeCloseTo(v, 3))
      pick.rotation.forEach((v, i) => expect(lap.rotation[k * 4 + i]).toBeCloseTo(v, 3))
      expect(lap.speed[k]).toBeCloseTo(pick.speed, 3)
      expect(lap.place[k]).toBeCloseTo(pick.place, 3)
      pick.sticks.forEach((v, i) => expect(lap.sticks[k * 4 + i]).toBeCloseTo(v, 3))
      expect(lap.load[k]).toBeCloseTo(pick.load, 3)
    }
  })

  it('gives each lap its own samples', () => {
    for (const lap of scene.laps) {
      expect(lap.position.length).toBe(lap.samples * 3)
      expect(lap.place[0]).toBe(0)
      expect(lap.place[lap.samples - 1]).toBeCloseTo(7, 3)
      expect(lap.gateTimes).toHaveLength(8)
      expect(lap.causes).toHaveLength(7)
    }
  })

  it('reads the line that nobody flew', () => {
    const [other] = scene.others
    expect(scene.others.map((line) => line.kind)).toEqual(['fastest', 'camera'])
    expect(other.kind).toBe('fastest')
    expect(other.samples).toBe(golden.other.samples)
    expect(other.place[other.samples - 1]).toBeCloseTo(7, 3)
    golden.other.last.forEach((v, i) => expect(other.position[(other.samples - 1) * 3 + i]).toBeCloseTo(v, 3))
  })

  it('reads a later file with a new kind of line and a new key', async () => {
    const file = await readFile(new URL('./golden.scene', import.meta.url))
    const raw = new Uint8Array(await unzip(new Uint8Array(file).buffer))
    const end = 12 + new DataView(raw.buffer).getUint32(8, true)
    const header = new TextDecoder().decode(raw.subarray(12, end))
    const later = header.replace('"kind":"fastest"', '"kind":"another"').replace('"madeUp"', '"newKey"')
    expect(later).toContain('another')
    expect(later).toContain('newKey')
    raw.set(new TextEncoder().encode(later), 12)
    const read = decode(raw.buffer)
    expect(read.others[1].kind).toBe('camera')
    expect(read.others[1].position).toEqual(scene.others[1].position)
    expect(read.laps[1].load).toEqual(scene.laps[1].load)
  })

  it('refuses another file', () => {
    expect(() => decode(new ArrayBuffer(64))).toThrow('not a lap3d scene')
    expect(() => decode(new ArrayBuffer(3))).toThrow('not a lap3d scene')
  })
})

describe('asSeen', () => {
  it('gives a lap the times and the reasons of its camera line', () => {
    const [fastest, camera] = scene.others
    const lap = asSeen(scene.laps[1], camera)
    expect(lap.time).toBeCloseTo(scene.laps[1].time + 0.002, 4)
    expect(lap.gateTimes).toHaveLength(8)
    expect(lap.number).toBe(2)
    expect(asSeen(scene.laps[1], fastest)).toBe(scene.laps[1])
    expect(asSeen(scene.laps[1], undefined)).toBe(scene.laps[1])
  })
})
