// The way of a lap as a ribbon. It is as wide as the drone, tilts with it, and has the colour of the speed.
import * as THREE from 'three'
import { speedRgb } from '../scene/colour'
import type { Line } from '../scene/load'

export type Ribbon = { mesh: THREE.Mesh; setTime: (seconds: number) => void; setDistance: (metres: number) => void; dispose: () => void }

// From far away the bright edges are thinner than a pixel, so the whole ribbon becomes bright.
const SOLID_FROM = 3 // m
const SOLID_AT = 9 // m

type Look = { width: number; colour: number | null; flown: number; ahead: number }

export const CHOSEN_LOOK: Look = { width: 0.2, colour: null, flown: 0.95, ahead: 0.2 }
export const GHOST_LOOK: Look = { width: 0.045, colour: 0xdff1ff, flown: 0.6, ahead: 0.22 }

export function buildRibbon(lap: Line, rate: number, domain: [number, number], look: Look): Ribbon {
  const n = lap.samples
  const positions = new Float32Array(n * 6)
  const colours = new Float32Array(n * 6)
  const times = new Float32Array(n * 2)
  const sides = new Float32Array(n * 2)
  const index = new Uint32Array((n - 1) * 6)
  const q = new THREE.Quaternion()
  const left = new THREE.Vector3()
  const down = new THREE.Vector3()
  const plain = look.colour === null ? null : new THREE.Color(look.colour)
  const shade = new THREE.Color()
  for (let k = 0; k < n; k++) {
    const r = lap.rotation
    q.set(r[k * 4 + 1], r[k * 4 + 2], r[k * 4 + 3], r[k * 4])
    left.set(0, look.width / 2, 0).applyQuaternion(q)
    down.set(0, 0, -0.02).applyQuaternion(q)
    for (let a = 0; a < 3; a++) {
      const middle = lap.position[k * 3 + a] + down.getComponent(a)
      positions[k * 6 + a] = middle + left.getComponent(a)
      positions[k * 6 + 3 + a] = middle - left.getComponent(a)
    }
    if (plain) shade.copy(plain)
    else shade.setRGB(...speedRgb(lap.speed[k], domain), THREE.SRGBColorSpace)
    colours.set([shade.r, shade.g, shade.b, shade.r, shade.g, shade.b], k * 6)
    times[k * 2] = times[k * 2 + 1] = k / rate
    sides.set([1, -1], k * 2)
    if (k < n - 1) index.set([k * 2, k * 2 + 1, k * 2 + 2, k * 2 + 1, k * 2 + 3, k * 2 + 2], k * 6)
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  geometry.setAttribute('color', new THREE.BufferAttribute(colours, 3))
  geometry.setAttribute('sampleTime', new THREE.BufferAttribute(times, 1))
  geometry.setAttribute('side', new THREE.BufferAttribute(sides, 1))
  geometry.setIndex(new THREE.BufferAttribute(index, 1))

  const now = { value: 0 }
  const solid = { value: 0 }
  const material = new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, side: THREE.DoubleSide, toneMapped: false, depthWrite: false })
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, { uNow: now, uSolid: solid, uFlown: { value: look.flown }, uAhead: { value: look.ahead } })
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float sampleTime, side; varying float vTime, vSide;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvTime = sampleTime; vSide = side;')
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying float vTime, vSide; uniform float uNow, uSolid, uFlown, uAhead;')
      .replace(
        '#include <color_fragment>',
        `#include <color_fragment>
        float rail = smoothstep(0.78, 0.86, abs(vSide)); // bright edges, so that you see the tilt
        float away = smoothstep(0.015, 0.09, abs(vTime - uNow)); // free around the drone
        diffuseColor.a = (vTime <= uNow ? uFlown : uAhead) * mix(0.55, 1.0, max(rail, uSolid)) * away;`,
      )
  }
  const mesh = new THREE.Mesh(geometry, material)
  mesh.castShadow = look.colour === null
  return {
    mesh,
    setTime: (seconds) => (now.value = seconds),
    setDistance: (metres) => (solid.value = THREE.MathUtils.smoothstep(metres, SOLID_FROM, SOLID_AT)),
    dispose: () => {
      geometry.dispose()
      material.dispose()
    },
  }
}
