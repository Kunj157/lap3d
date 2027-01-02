// Reads the scene file that src/lap3d/scene.py writes. docs/contract.md has the layout.

export type Vec3 = [number, number, number]

export type Gate = {
  number: number
  centre: Vec3
  /** Unit vector in the direction of flight */
  normal: Vec3
  /** As the arriving pilot sees the gate: top left, top right, bottom right, bottom left */
  corners: [Vec3, Vec3, Vec3, Vec3]
}

export type Cause = {
  kind: 'way' | 'entry' | 'turn' | 'throttle'
  text: string
  /** Seconds from the start of the lap: the moment to look at */
  time: number
  /** Its share of the lost time. Negative: the lap won time here */
  seconds: number
}

export type Pilot = {
  /** g */
  maxLoad: number
  /** 0 to 1, average */
  throttle: number
  /** Metres from the drone to the nearest edge of a gate, the smallest of the lap */
  margin: number
  marginGate: number
  /** Full travels of the roll, the pitch and the yaw stick per second */
  stickTravel: number
}

export type LapHead = {
  flight: string
  /** From 1 in each flight */
  number: number
  /** Seconds in the flight */
  start: number
  /** Lap time in seconds */
  time: number
  /** Seconds from the start of the lap: 8 gate passes, from 0 to the lap time */
  gateTimes: number[]
  /** Metres */
  length: number
  /** m/s */
  topSpeed: number
  pilot: Pilot
  /** For each of the 7 parts, the largest first, and then the largest gain. Empty: no clear cause, or no lost time */
  causes: Cause[][]
  samples: number
}

export type Header = {
  /** Samples per second */
  rate: number
  gates: Gate[]
  laps: LapHead[]
  /** Index of the best lap */
  best: number
  /** The smallest time of each part, and the index of the lap that flew it */
  bestParts: { time: number; lap: number }[]
  madeUp: boolean
}

/** One lap. Sample k is k / rate seconds after the start of the lap. */
export type Lap = LapHead & {
  /** Metres, hall axes, z up: x, y, z of each sample */
  position: Float32Array
  /** Unit quaternion, body to hall: w, x, y, z of each sample. three.js wants x, y, z, w */
  rotation: Float32Array
  /** m/s */
  speed: Float32Array
  /** Where the lap is on the track: 0 at the start gate, 7 at the end. It never goes back */
  place: Float32Array
  /** roll, pitch, yaw from -1 to 1 and throttle from 0 to 1, of each sample */
  sticks: Float32Array
  /** g */
  load: Float32Array
}

export type Scene = Omit<Header, 'laps'> & { laps: Lap[] }

const MAGIC = 'LAP3D002'
const POSITION_STEP = 0.001
const ROTATION_STEP = 1 / 32767
const SPEED_STEP = 0.001
const PLACE_STEP = 1 / 9000
const STICK_STEP = 0.001
const LOAD_STEP = 0.001

export function decode(raw: ArrayBuffer): Scene {
  const text = new TextDecoder()
  if (raw.byteLength < 12 || text.decode(new Uint8Array(raw, 0, 8)) !== MAGIC)
    throw new Error('This is not a lap3d scene file')
  const headLength = new DataView(raw).getUint32(8, true)
  const header = JSON.parse(text.decode(new Uint8Array(raw, 12, headLength))) as Header
  const total = header.laps.reduce((sum, lap) => sum + lap.samples, 0)

  let at = 12 + headLength
  const column = (type: typeof Int16Array | typeof Uint16Array, width: number, step: number) => {
    const values = Float32Array.from(new type(raw, at, total * width), (v) => v * step)
    at += total * width * 2
    return values
  }
  const position = column(Int16Array, 3, POSITION_STEP)
  const rotation = column(Int16Array, 4, ROTATION_STEP)
  const speed = column(Uint16Array, 1, SPEED_STEP)
  const place = column(Uint16Array, 1, PLACE_STEP)
  const sticks = column(Int16Array, 4, STICK_STEP)
  const load = column(Uint16Array, 1, LOAD_STEP)

  let first = 0
  const laps = header.laps.map((lap) => {
    const a = first
    const b = (first += lap.samples)
    return {
      ...lap,
      position: position.subarray(a * 3, b * 3),
      rotation: rotation.subarray(a * 4, b * 4),
      speed: speed.subarray(a, b),
      place: place.subarray(a, b),
      sticks: sticks.subarray(a * 4, b * 4),
      load: load.subarray(a, b),
    }
  })
  return { ...header, laps }
}

export async function unzip(data: ArrayBuffer): Promise<ArrayBuffer> {
  const head = new Uint8Array(data, 0, Math.min(2, data.byteLength))
  // Some servers unzip the file on the way.
  if (head[0] !== 0x1f || head[1] !== 0x8b) return data
  return new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
}

export async function loadScene(url: string): Promise<Scene> {
  const answer = await fetch(url)
  if (!answer.ok) throw new Error(`The scene file did not load (${answer.status})`)
  return decode(await unzip(await answer.arrayBuffer()))
}
