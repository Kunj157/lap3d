// A 5 inch race drone at its true size. Body axes: x forward, y left, z up, metres.
import * as THREE from 'three'

const MOTOR = 0.215 / 2 // from the centre to each motor; the paper gives 215 mm from motor to motor
const PROP_RADIUS = 0.0645
const CARBON = 0x1b1d20
const CAMERA_TILT = 0.6

export type Drone = { group: THREE.Group; spin: (radians: number) => void; dispose: () => void }

export function buildDrone(colour: number, ghost: boolean): Drone {
  const group = new THREE.Group()
  const owned: { dispose(): void }[] = []
  const keep = <T extends { dispose(): void }>(thing: T) => {
    owned.push(thing)
    return thing
  }
  const material = (c: number, roughness: number, metalness = 0) =>
    keep(
      ghost
        ? new THREE.MeshStandardMaterial({ color: colour, roughness: 0.5, transparent: true, opacity: 0.5, emissive: colour, emissiveIntensity: 0.25 })
        : new THREE.MeshStandardMaterial({ color: c, roughness, metalness, emissive: c, emissiveIntensity: c === colour ? 0.22 : 0 }),
    )
  const carbon = material(CARBON, 0.45, 0.2)
  const paint = material(colour, 0.42)
  const metal = material(0xb9bec6, 0.25, 0.9)
  const glass = material(0x0a0d14, 0.08, 0.3)
  const marker = material(0xd9dbdd, 0.55)

  const add = (geometry: THREE.BufferGeometry, mat: THREE.Material, x: number, y: number, z: number, parent: THREE.Object3D = group) => {
    const mesh = new THREE.Mesh(keep(geometry), mat)
    mesh.position.set(x, y, z)
    mesh.castShadow = !ghost
    mesh.receiveShadow = !ghost
    parent.add(mesh)
    return mesh
  }

  // Frame, electronics, battery and canopy
  add(new THREE.BoxGeometry(0.13, 0.042, 0.004), carbon, 0, 0, 0)
  add(new THREE.BoxGeometry(0.12, 0.036, 0.003), carbon, 0, 0, 0.032)
  add(new THREE.BoxGeometry(0.05, 0.034, 0.02), metal, 0, 0, 0.014)
  add(new THREE.BoxGeometry(0.082, 0.042, 0.036), paint, -0.012, 0, 0.052)
  add(new THREE.BoxGeometry(0.014, 0.044, 0.038), carbon, -0.012, 0, 0.052)
  add(new THREE.CylinderGeometry(0.014, 0.025, 0.05, 4, 1).rotateY(Math.PI / 4), paint, 0.048, 0, 0.02).rotation.z = -Math.PI / 2
  const camera = new THREE.Group()
  camera.position.set(0.078, 0, 0.03)
  camera.rotation.y = -CAMERA_TILT
  group.add(camera)
  add(new THREE.BoxGeometry(0.02, 0.022, 0.022), carbon, 0, 0, 0, camera)
  add(new THREE.CylinderGeometry(0.008, 0.009, 0.014, 20), glass, 0.015, 0, 0, camera).rotation.z = Math.PI / 2
  const mast = add(new THREE.CylinderGeometry(0.0016, 0.0016, 0.075, 6), carbon, -0.085, 0, 0.055)
  mast.rotation.set(Math.PI / 2, -0.5, 0, 'YXZ')
  add(new THREE.CylinderGeometry(0.008, 0.008, 0.012, 16), paint, -0.103, 0, 0.088).rotation.set(Math.PI / 2, -0.5, 0, 'YXZ')
  const light = keep(new THREE.MeshBasicMaterial({ color: ghost ? colour : 0xff4a2e, toneMapped: false, transparent: ghost, opacity: ghost ? 0.7 : 1 }))
  add(new THREE.BoxGeometry(0.004, 0.036, 0.008), light, -0.067, 0, 0.012)
  // The balls that the motion capture cameras see
  for (const [x, y, z] of [[0.05, 0.034, 0.038], [-0.055, -0.036, 0.04], [-0.03, 0.05, 0.036]]) add(new THREE.SphereGeometry(0.0065, 12, 8), marker, x, y, z)

  const disc = keep(
    new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: ghost ? 0.14 : 0.13, side: THREE.DoubleSide, depthWrite: false }),
  )
  const props: { object: THREE.Object3D; way: number }[] = []
  ;[45, 135, 225, 315].forEach((degrees, i) => {
    const angle = (degrees * Math.PI) / 180
    const [c, s] = [Math.cos(angle), Math.sin(angle)]
    const arm = add(new THREE.BoxGeometry(MOTOR, 0.018, 0.008), carbon, (MOTOR / 2) * c, (MOTOR / 2) * s, 0)
    arm.rotation.z = angle
    add(new THREE.CylinderGeometry(0.0145, 0.0145, 0.008, 20), carbon, MOTOR * c, MOTOR * s, 0.007).rotation.x = Math.PI / 2
    add(new THREE.CylinderGeometry(0.014, 0.0145, 0.014, 20), paint, MOTOR * c, MOTOR * s, 0.018).rotation.x = Math.PI / 2
    const prop = new THREE.Group()
    prop.position.set(MOTOR * c, MOTOR * s, 0.028)
    for (let blade = 0; blade < 3; blade++) {
      const turn = new THREE.Group()
      turn.rotation.z = (blade * 2 * Math.PI) / 3
      add(new THREE.BoxGeometry(PROP_RADIUS, 0.012, 0.0014), paint, PROP_RADIUS / 2, 0, 0, turn).rotation.x = 0.35
      prop.add(turn)
    }
    const blur = new THREE.Mesh(keep(new THREE.RingGeometry(0.012, PROP_RADIUS, 40)), disc)
    prop.add(blur)
    group.add(prop)
    props.push({ object: prop, way: i % 2 ? 1 : -1 })
  })

  return {
    group,
    spin: (radians) => props.forEach(({ object, way }) => (object.rotation.z = radians * way)),
    dispose: () => owned.forEach((thing) => thing.dispose()),
  }
}
