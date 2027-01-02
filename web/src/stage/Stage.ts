// Draws the race with three.js: the hall, the chosen lap and its rival. World: metres, z up.
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { speedDomain } from '../scene/colour'
import type { Line, Scene } from '../scene/load'
import { chase, cockpit, side, wholeTrack, type Pose, type View } from './cameras'
import { buildDrone, type Drone } from './drone'
import { addFloor, addGates, addLight, HALL_COLOUR, LIGHT_HEIGHT, type Box } from './hall'
import { Path } from './path'
import { buildRibbon, CHOSEN_LOOK, GHOST_LOOK, type Ribbon } from './ribbon'

export type { View } from './cameras'
export type Covered = { bottom: number; right: number }

const CHOSEN_COLOUR = 0xf0b92d
const GHOST_COLOUR = 0xbfe6ff
const GLIDE_MS = 800
const LOOK_AROUND_MS = 8000
const DRONE_WIDTH = 0.3 // m, with the propellers
const SMALLEST_DRONE = 34 // px. From far away the drones are drawn larger than they are
const PROP_TURNS = 23 // turns for each second of the lap, slow enough to see the blades
const FOG_NEAR = 16 // m
const FOG_DEPTH = 30 // m
const SLOW_FRAME_MS = 45
const PIXEL_RATIOS = [2, 1.5, 1, 0.75]

const ease = (t: number) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2)

type Flyer = { path: Path; drone: Drone; ribbon: Ribbon }

export class Stage {
  /** The visitor turned the camera by hand. */
  onFreeView: () => void = () => {}
  /** The browser took the 3D memory away (true) or gave it back (false). Phones do this to pages in the background. */
  onLost: (lost: boolean) => void = () => {}
  /** After each picture, for the labels in the HTML. */
  private drawn: () => void = () => {}
  private readonly renderer: THREE.WebGLRenderer
  private readonly world = new THREE.Scene()
  private readonly fog = new THREE.Fog(HALL_COLOUR, FOG_NEAR, FOG_NEAR + FOG_DEPTH)
  private readonly camera = new THREE.PerspectiveCamera(50, 1, 0.04, 120)
  private readonly controls: OrbitControls
  private readonly domain: [number, number]
  private readonly box: Box
  private readonly reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
  private readonly reflections: THREE.WebGLRenderTarget
  private readonly roof: THREE.Object3D
  private ghost: Flyer | null = null
  private chosen!: Flyer
  private view: View | 'free' = 'chase'
  private freeFollows = true
  private seconds = 0
  private glide: { from: Pose; start: number } | null = null
  private turn: { start: number; from: THREE.Vector3; done: () => void } | null = null
  private covered: Covered = { bottom: 0, right: 0 }
  private dirty = true
  private quality = 0
  private slowFrames = 0
  private lastDraw = 0

  constructor(
    private readonly host: HTMLElement,
    private readonly scene: Scene,
    chosen: number,
    rival: Line,
  ) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    this.renderer.shadowMap.enabled = true
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 1.1
    host.append(this.renderer.domElement)
    this.renderer.domElement.addEventListener('webglcontextlost', () => this.onLost(true))
    this.renderer.domElement.addEventListener('webglcontextrestored', () => this.onLost(false))
    this.world.background = new THREE.Color(HALL_COLOUR)
    this.world.fog = this.fog
    this.camera.up.set(0, 0, 1) // OrbitControls reads it only once, when it is made
    const room = new RoomEnvironment()
    const generator = new THREE.PMREMGenerator(this.renderer)
    this.reflections = generator.fromScene(room, 0.04)
    this.world.environment = this.reflections.texture
    this.world.environmentIntensity = 0.35
    generator.dispose()
    room.dispose()

    this.domain = speedDomain(scene.laps.map((lap) => lap.speed))
    this.box = this.measure()
    addFloor(this.world, this.box)
    addGates(this.world, scene.gates)
    this.roof = addLight(this.world, this.box)

    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    this.controls.enablePan = false
    this.controls.minDistance = 0.5
    this.controls.maxDistance = 60 // m. On a phone, the whole track needs about 40 m
    this.controls.maxPolarAngle = Math.PI / 2 + 0.35
    this.controls.addEventListener('start', this.takeOver)
    this.controls.addEventListener('change', () => (this.dirty = true))

    this.setChosen(chosen, rival)
    this.resize()
  }

  private measure(): Box {
    const box = new THREE.Box3()
    for (const gate of this.scene.gates) for (const corner of gate.corners) box.expandByPoint(new THREE.Vector3(...corner))
    const p = new THREE.Vector3()
    for (const lap of this.scene.laps) for (let k = 0; k < lap.samples; k += 8) box.expandByPoint(p.fromArray(lap.position, k * 3))
    return box
  }

  private addFlyer(lap: Line, colour: number, ghost: boolean): Flyer {
    const flyer = {
      path: new Path(lap, this.scene.rate),
      drone: buildDrone(colour, ghost),
      ribbon: buildRibbon(lap, this.scene.rate, this.domain, ghost ? GHOST_LOOK : CHOSEN_LOOK),
    }
    this.world.add(flyer.drone.group, flyer.ribbon.mesh)
    return flyer
  }

  private get flyers(): Flyer[] {
    return this.ghost ? [this.chosen, this.ghost] : [this.chosen]
  }

  private removeFlyer(flyer: Flyer) {
    this.world.remove(flyer.drone.group, flyer.ribbon.mesh)
    flyer.drone.dispose()
    flyer.ribbon.dispose()
  }

  /** The rival is the pale drone. When it is the chosen lap itself, there is no pale drone. */
  setChosen(index: number, rival: Line) {
    const old = this.chosen
    const lap = this.scene.laps[index]
    this.chosen = this.addFlyer(lap, CHOSEN_COLOUR, false)
    if (old) {
      // A camera that follows the drone moves on from here to the new lap.
      this.chosen.drone.group.position.copy(old.drone.group.position)
      this.removeFlyer(old)
    }
    if (this.ghost) this.removeFlyer(this.ghost)
    this.ghost = rival === lap ? null : this.addFlyer(rival, GHOST_COLOUR, true)
    this.setTime(this.seconds)
  }

  setTime(seconds: number) {
    const before = this.chosen.drone.group.position.clone()
    this.seconds = seconds
    for (const flyer of this.flyers) {
      const { group } = flyer.drone
      const own = Math.min(seconds, flyer.path.lap.time) // the faster drone waits at the finish
      flyer.path.position(own, group.position)
      flyer.path.rotation(own, group.quaternion)
      flyer.drone.spin((seconds * PROP_TURNS * 2 * Math.PI) % (2 * Math.PI))
      flyer.ribbon.setTime(seconds)
    }
    if (this.view === 'free' && this.freeFollows) {
      const moved = this.chosen.drone.group.position.clone().sub(before)
      this.camera.position.add(moved)
      this.controls.target.add(moved)
    }
    this.dirty = true
  }

  setView(view: View) {
    this.stopTurn()
    this.glide = { from: this.pose(), start: performance.now() }
    this.view = view
    this.dirty = true
  }

  private readonly takeOver = () => {
    this.stopTurn()
    this.glide = null
    if (this.view === 'free') return
    this.freeFollows = this.view !== 'track'
    this.camera.up.set(0, 0, 1)
    if (this.freeFollows) this.controls.target.copy(this.chosen.drone.group.position)
    this.view = 'free'
    this.onFreeView()
  }

  /** The time stands still, and the camera goes once around the chosen drone. */
  lookAround(done: () => void) {
    this.stopTurn()
    if (this.reduced) return done()
    this.glide = { from: this.pose(), start: performance.now() }
    this.view = 'free'
    this.freeFollows = true
    const from = this.camera.position.clone().sub(this.chosen.drone.group.position)
    this.turn = { start: performance.now(), from, done }
    this.dirty = true
  }

  stopTurn() {
    const turn = this.turn
    this.turn = null
    turn?.done()
  }

  private get narrow() {
    return this.host.clientWidth < this.host.clientHeight
  }

  private pose(): Pose {
    return { position: this.camera.position.clone(), target: this.controls.target.clone(), up: this.camera.up.clone(), fov: this.camera.fov }
  }

  private poseOf(view: View): Pose {
    const { path } = this.chosen
    if (view === 'chase') return chase(path, this.seconds, this.narrow)
    if (view === 'cockpit') return cockpit(path, this.seconds, this.narrow)
    if (view === 'side') return side(path, this.seconds, this.box, this.narrow)
    const free = [this.host.clientWidth - this.covered.right, this.host.clientHeight - this.covered.bottom]
    const pose = wholeTrack(this.box, free[0] / Math.max(free[1], 1))
    // The camera shows the full height. The track must fit into the free part of it.
    const scale = Math.max(free[1], 1) / Math.max(this.host.clientHeight, 1)
    pose.fov = (2 * Math.atan(Math.tan((pose.fov * Math.PI) / 360) / scale) * 180) / Math.PI
    return pose
  }

  private orbitPose(now: number): Pose {
    const { start, from } = this.turn!
    const t = Math.min((now - start) / LOOK_AROUND_MS, 1)
    const angle = Math.atan2(from.y, from.x) + ease(t) * Math.PI * 2
    const drone = this.chosen.drone.group.position
    const radius = this.narrow ? 1 : 0.72
    const height = 0.22 + 0.2 * Math.sin(t * Math.PI * 2)
    const position = drone.clone().add(new THREE.Vector3(Math.cos(angle) * radius, Math.sin(angle) * radius, height))
    if (t >= 1) this.stopTurn()
    return { position, target: drone.clone(), up: new THREE.Vector3(0, 0, 1), fov: 46 }
  }

  private apply(pose: Pose) {
    this.camera.position.copy(pose.position)
    this.camera.up.copy(pose.up)
    this.controls.target.copy(pose.target)
    this.camera.lookAt(pose.target)
    if (Math.abs(this.camera.fov - pose.fov) > 0.01) {
      this.camera.fov = pose.fov
      this.camera.updateProjectionMatrix()
    }
  }

  /** covered: pixels that the panels hide. The picture moves to the middle of the free part. */
  resize(covered = this.covered) {
    this.covered = covered
    const { clientWidth: w, clientHeight: h } = this.host
    if (!w || !h) return
    const ratio = Math.min(devicePixelRatio, PIXEL_RATIOS[this.quality])
    this.renderer.setPixelRatio(ratio)
    this.renderer.setSize(w, h)
    this.camera.aspect = w / h
    this.camera.setViewOffset(w, h, covered.right / 2, covered.bottom / 2, w, h)
    this.camera.updateProjectionMatrix()
    this.dirty = true
  }

  /** A place in the hall as pixels on the stage. null: behind the camera. */
  onScreen(x: number, y: number, z: number): { x: number; y: number; distance: number } | null {
    const p = new THREE.Vector3(x, y, z)
    const distance = p.distanceTo(this.camera.position)
    p.project(this.camera)
    if (p.z > 1 || p.z < -1) return null
    return { x: ((p.x + 1) / 2) * this.host.clientWidth, y: ((1 - p.y) / 2) * this.host.clientHeight, distance }
  }

  /** Calls this after each picture, and draws one now, because a paused page draws nothing by itself. */
  set onDraw(call: () => void) {
    this.drawn = call
    this.dirty = true
  }

  /** The point over the pale drone for its label. null: there is none. */
  get ghostLabel(): THREE.Vector3 | null {
    if (!this.ghost) return null
    const { position, scale } = this.ghost.drone.group
    return position.clone().setZ(position.z + 0.15 * scale.x)
  }

  /** Draws a picture only if something changed. */
  render(now: number) {
    const moving = this.glide !== null || this.turn !== null
    if (!moving && !this.dirty) {
      this.lastDraw = 0
      return
    }
    this.dirty = false
    let pose = this.turn ? this.orbitPose(now) : this.view === 'free' ? null : this.poseOf(this.view)
    if (pose && this.glide) {
      const t = this.reduced ? 1 : Math.min((now - this.glide.start) / GLIDE_MS, 1)
      const e = ease(Math.max(t, 0))
      const { from } = this.glide
      pose = {
        position: from.position.clone().lerp(pose.position, e),
        target: from.target.clone().lerp(pose.target, e),
        up: from.up.clone().lerp(pose.up, e).normalize(),
        fov: from.fov + (pose.fov - from.fov) * e,
      }
      if (t >= 1) this.glide = null
    } else if (this.glide) this.glide = null
    if (pose) this.apply(pose)
    else this.controls.update()
    this.sizeDrones()
    this.chosen.drone.group.visible = this.view !== 'cockpit' || this.glide !== null
    // The fog starts behind the track, also when the camera is far away.
    this.fog.near = Math.max(FOG_NEAR, this.camera.position.distanceTo(this.controls.target) + 10)
    this.fog.far = this.fog.near + FOG_DEPTH
    this.roof.visible = this.camera.position.z < LIGHT_HEIGHT - 1
    this.renderer.render(this.world, this.camera)
    this.drawn()
    this.watchSpeed(now)
  }

  private sizeDrones() {
    const perMetre = this.host.clientHeight / (2 * Math.tan((this.camera.fov * Math.PI) / 360))
    for (const { drone, ribbon } of this.flyers) {
      const distance = Math.max(this.camera.position.distanceTo(drone.group.position), 0.05)
      const pixels = (DRONE_WIDTH * perMetre) / distance
      ribbon.setDistance(distance)
      drone.group.scale.setScalar(Math.max(SMALLEST_DRONE / pixels, 1))
    }
  }

  /** On a slow computer, draw fewer pixels. */
  private watchSpeed(now: number) {
    const took = this.lastDraw ? now - this.lastDraw : 0
    this.lastDraw = now
    this.slowFrames = took > SLOW_FRAME_MS && took < 1000 ? this.slowFrames + 1 : 0
    while (this.slowFrames > 12 && this.quality < PIXEL_RATIOS.length - 1) {
      this.slowFrames = 0
      const before = Math.min(devicePixelRatio, PIXEL_RATIOS[this.quality])
      this.quality++
      if (Math.min(devicePixelRatio, PIXEL_RATIOS[this.quality]) < before) this.resize()
      else this.slowFrames = 13
    }
  }

  dispose() {
    this.onLost = () => {} // the browser can still send events for the old canvas
    this.controls.dispose()
    for (const flyer of this.flyers) this.removeFlyer(flyer)
    this.reflections.dispose()
    this.world.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) return
      o.geometry.dispose()
      for (const material of [o.material].flat() as THREE.MeshStandardMaterial[]) {
        material.map?.dispose()
        material.dispose()
      }
      if (o instanceof THREE.InstancedMesh) o.dispose()
    })
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
