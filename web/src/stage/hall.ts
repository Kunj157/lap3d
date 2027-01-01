// The race hall: painted floor, striped gates with stands, and lights. The gates stand where they were measured.
import * as THREE from 'three'
import type { Gate } from '../scene/load'

const COLOURS = { hall: '#0d1013', floor: '#17566b', outside: '#0f2b36', paint: '#e9edec', stripe: '#e2402b', stripeLight: '#f1eee6', steel: '#3a4148' }
const OUTER = 2.134 // m, outer side of a gate: 7 feet in the paper
const DEPTH = 0.1
const STRIPES = 5 // on each side, between the corners
export const LIGHT_HEIGHT = 7.5

export const HALL_COLOUR = COLOURS.hall

export type Box = { min: THREE.Vector3; max: THREE.Vector3 }

export function addFloor(world: THREE.Object3D, box: Box) {
  const centre = box.min.clone().add(box.max).multiplyScalar(0.5)
  const half = new THREE.Vector2((box.max.x - box.min.x) / 2 + 1.2, (box.max.y - box.min.y) / 2 + 1.2)
  const material = new THREE.MeshStandardMaterial({ roughness: 0.62, metalness: 0 })
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, {
      uCentre: { value: new THREE.Vector2(centre.x, centre.y) },
      uHalf: { value: half },
      uFloor: { value: new THREE.Color(COLOURS.floor) },
      uOutside: { value: new THREE.Color(COLOURS.outside) },
      uPaint: { value: new THREE.Color(COLOURS.paint) },
    })
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec2 vFloor;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvFloor = (modelMatrix * vec4(position, 1.0)).xy;')
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        varying vec2 vFloor;
        uniform vec2 uCentre, uHalf; uniform vec3 uFloor, uOutside, uPaint;`,
      )
      .replace(
        '#include <color_fragment>',
        `#include <color_fragment>
        vec2 p = vFloor - uCentre;
        vec2 q = abs(p) - uHalf;
        float edge = max(q.x, q.y);
        float w = fwidth(edge);
        vec3 ground = mix(uFloor, uOutside, smoothstep(-w, w, edge));
        // Mats of 1 m: every second one is a little lighter, with a dark joint
        vec2 mat = floor(vFloor);
        ground *= 1.0 + 0.09 * (mod(mat.x + mat.y, 2.0) - 0.5);
        vec2 joint = abs(fract(vFloor + 0.5) - 0.5);
        vec2 jw = fwidth(vFloor);
        ground *= 1.0 - 0.22 * (1.0 - smoothstep(0.006, 0.006 + max(jw.x, jw.y), min(joint.x, joint.y)));
        float border = 1.0 - smoothstep(0.05 - w * 0.5, 0.05 + w, abs(edge));
        diffuseColor.rgb = mix(ground, uPaint, border);`,
      )
  }
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(90, 70), material)
  floor.position.set(centre.x, centre.y, 0)
  floor.receiveShadow = true
  world.add(floor)
}

function decal(draw: (c: CanvasRenderingContext2D, size: number) => void, width: number, height: number, opacity: number) {
  const size = 256
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = Math.round((size * height) / width)
  draw(canvas.getContext('2d')!, size)
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  map.anisotropy = 8
  const material = new THREE.MeshStandardMaterial({ map, transparent: true, opacity, roughness: 0.7, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 })
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, height), material)
  mesh.receiveShadow = true
  return mesh
}

/** Turns the local x, y, z of an object into left to right, up, and the way of flight of a gate. */
function gateBasis(gate: Gate) {
  const [tl, tr, br, bl] = gate.corners.map((c) => new THREE.Vector3(...c))
  const right = tr.clone().add(br).sub(tl).sub(bl).normalize()
  const normal = new THREE.Vector3(...gate.normal)
  const up = new THREE.Vector3().crossVectors(right, normal).normalize()
  const opening = (tl.distanceTo(tr) + tr.distanceTo(br) + br.distanceTo(bl) + bl.distanceTo(tl)) / 4
  const turn = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(right, up, right.clone().cross(up)))
  return { right, up, turn, opening, centre: new THREE.Vector3(...gate.centre) }
}

export function addGates(world: THREE.Object3D, gates: Gate[]) {
  const perGate = 4 * (STRIPES + 1)
  const frame = new THREE.InstancedMesh(
    new THREE.BoxGeometry(1, 1, 1),
    new THREE.MeshStandardMaterial({ roughness: 0.68 }),
    gates.length * perGate,
  )
  const red = new THREE.Color(COLOURS.stripe)
  const white = new THREE.Color(COLOURS.stripeLight)
  const steel = new THREE.MeshStandardMaterial({ color: COLOURS.steel, roughness: 0.4, metalness: 0.7 })
  const matrix = new THREE.Matrix4()
  gates.forEach((gate, g) => {
    const { right, up, turn, opening, centre } = gateBasis(gate)
    const band = (OUTER - opening) / 2
    const stripe = opening / STRIPES
    const at = (opening + band) / 2
    for (let side = 0; side < 4; side++) {
      const [along, out] = [
        [right, up],
        [up, right.clone().negate()],
        [right.clone().negate(), up.clone().negate()],
        [up.clone().negate(), right],
      ][side]
      for (let i = 0; i <= STRIPES; i++) {
        // The last piece of each side is the corner.
        const corner = i === STRIPES
        const s = corner ? at : -opening / 2 + (i + 0.5) * stripe
        const position = centre.clone().addScaledVector(out, at).addScaledVector(along, s)
        const flat = side % 2 === 0
        const long = corner ? band : stripe
        const scale = flat ? new THREE.Vector3(long, band, DEPTH) : new THREE.Vector3(band, long, DEPTH)
        const k = g * perGate + side * (STRIPES + 1) + i
        frame.setMatrixAt(k, matrix.compose(position, turn, scale))
        frame.setColorAt(k, i % 2 ? white : red)
      }
    }
    // Two stands from the floor to the lower edge
    const bottom = centre.z - OUTER / 2
    const below = gates.some((o) => o !== gate && o.centre[2] < gate.centre[2] && Math.hypot(o.centre[0] - gate.centre[0], o.centre[1] - gate.centre[1]) < 0.5)
    if (bottom > 0.08 && !below)
      for (const sign of [-1, 1]) {
        const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, bottom, 12), steel)
        pole.rotation.x = Math.PI / 2
        pole.position.copy(centre).addScaledVector(right, sign * at).setZ(bottom / 2)
        const foot = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.5, 0.04), steel)
        foot.position.set(pole.position.x, pole.position.y, 0.02)
        pole.castShadow = foot.castShadow = pole.receiveShadow = true
        world.add(pole, foot)
      }
    const number = decal(
      (c, size) => {
        c.fillStyle = COLOURS.paint
        c.font = `600 ${size * 0.95}px 'Bricolage Grotesque Variable', sans-serif`
        c.textAlign = 'center'
        c.textBaseline = 'middle'
        c.fillText(String(gate.number), size / 2, size / 2 + size * 0.04)
      },
      1.5,
      1.5,
      0.85,
    )
    const normal = new THREE.Vector3(...gate.normal).setZ(0).normalize()
    number.position.copy(centre).addScaledVector(normal, -1.7).setZ(0.006)
    number.rotation.z = Math.atan2(normal.y, normal.x) - Math.PI / 2
    world.add(number)
  })
  frame.castShadow = frame.receiveShadow = true
  world.add(frame)

  const line = decal(
    (c, size) => {
      const cell = size / 12
      for (let x = 0; x < 12; x++)
        for (let y = 0; y < 3; y++) {
          c.fillStyle = (x + y) % 2 ? '#14181b' : COLOURS.paint
          c.fillRect(x * cell, y * cell, cell, cell)
        }
    },
    2.4,
    0.6,
    0.95,
  )
  const start = new THREE.Vector3(...gates[0].normal)
  line.position.set(gates[0].centre[0], gates[0].centre[1], 0.007)
  line.rotation.z = Math.atan2(start.y, start.x) - Math.PI / 2
  world.add(line)
}

/** Adds the lights. Returns the roof, so that the stage can hide it from a camera above it. */
export function addLight(world: THREE.Object3D, box: Box): THREE.Object3D {
  const centre = box.min.clone().add(box.max).multiplyScalar(0.5)
  world.add(new THREE.HemisphereLight('#dcecff', '#1d3a44', 1.0))
  const key = new THREE.DirectionalLight('#fff3df', 2.9)
  key.position.set(centre.x - 3, centre.y - 5, 14)
  key.target.position.set(centre.x, centre.y, 0)
  key.castShadow = true
  key.shadow.mapSize.set(2048, 2048)
  key.shadow.bias = -0.0005
  key.shadow.normalBias = 0.015
  const reach = Math.max(box.max.x - box.min.x, box.max.y - box.min.y) / 2 + 2
  Object.assign(key.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 1, far: 30 })
  const rim = new THREE.DirectionalLight('#9fc4ff', 1.3)
  rim.position.set(centre.x + 8, centre.y + 12, 6)
  rim.target.position.copy(key.target.position)
  world.add(key, key.target, rim, rim.target)

  // Light bars under the roof. They pass over the cockpit view and show the speed.
  const roof = new THREE.Group()
  world.add(roof)
  const bar = new THREE.MeshBasicMaterial({ color: '#dfeaf2' })
  const beam = new THREE.MeshStandardMaterial({ color: '#1b2126', roughness: 0.8 })
  for (let x = Math.ceil(box.min.x / 4) * 4; x <= box.max.x; x += 4) {
    const truss = new THREE.Mesh(new THREE.BoxGeometry(0.18, box.max.y - box.min.y + 8, 0.25), beam)
    truss.position.set(x, centre.y, LIGHT_HEIGHT + 0.2)
    roof.add(truss)
    for (const y of [-3, 0, 3]) {
      const lamp = new THREE.Mesh(new THREE.BoxGeometry(0.12, 1.5, 0.05), bar)
      lamp.position.set(x, centre.y + y, LIGHT_HEIGHT)
      roof.add(lamp)
    }
  }
  return roof
}
