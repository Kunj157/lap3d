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

export type LineHead = {
  /** Lap time in seconds */
  time: number
  /** Seconds from the start of the lap: 8 gate passes, from 0 to the lap time */
  gateTimes: number[]
  /** Metres */
  length: number
  /** m/s */
  topSpeed: number
  samples: number
}

export type LapHead = LineHead & {
  flight: string
  /** From 1 in each flight */
  number: number
  /** Seconds in the flight */
  start: number
  pilot: Pilot
  /** For each of the 7 parts, the largest first, and then the largest gain. Empty: no clear cause, or no lost time */
  causes: Cause[][]
}

/**
 * A lap that nobody measured like this.
 * fastest: calculated, with this thrust limit in g.
 * camera: the lap with this index, as the camera of the drone and the IMU see it, at the same moments as the
 *   measured lap. ownGateTimes are the gate times that the camera path itself gives, from its own start.
 *   causes are the reasons of the report that uses only the camera and the recorder.
 */
export type OtherHead = LineHead & ({ kind: 'fastest'; load: number } | { kind: 'camera'; lap: number; ownGateTimes: number[]; causes: Cause[][] })

export type Header = {
  /** Samples per second */
  rate: number
  gates: Gate[]
  laps: LapHead[]
  others: OtherHead[]
  /** Index of the best lap */
  best: number
  /** The smallest time of each part, and the index of the lap that flew it */
  bestParts: { time: number; lap: number }[]
  madeUp: boolean
}

/** One way around the track. Sample k is k / rate seconds after the start of the lap. */
export type Line = LineHead & {
  /** Metres, hall axes, z up: x, y, z of each sample */
  position: Float32Array
  /** Unit quaternion, body to hall: w, x, y, z of each sample. three.js wants x, y, z, w */
  rotation: Float32Array
  /** m/s */
  speed: Float32Array
  /** Where the lap is on the track: 0 at the start gate, 7 at the end. It never goes back */
  place: Float32Array
}

export type Lap = LapHead &
  Line & {
  /** roll, pitch, yaw from -1 to 1 and throttle from 0 to 1, of each sample */
  sticks: Float32Array
  /** g */
  load: Float32Array
}

export type Other = OtherHead & Line

export type Scene = Omit<Header, 'laps' | 'others'> & { laps: Lap[]; others: Other[] }

const MAGIC = 'LAP3D003'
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
  let at = 12 + headLength
  /** One array of all these lines, cut into one piece for each line. */
  const column = (heads: LineHead[], type: typeof Int16Array | typeof Uint16Array, width: number, step: number) => {
    const total = heads.reduce((sum, { samples }) => sum + samples, 0)
    const values = Float32Array.from(new type(raw, at, total * width), (v) => v * step)
    at += total * width * 2
    let first = 0
    return heads.map(({ samples }) => values.subarray(first * width, (first += samples) * width))
  }
  const lines = (heads: LineHead[]) => {
    const position = column(heads, Int16Array, 3, POSITION_STEP)
    const rotation = column(heads, Int16Array, 4, ROTATION_STEP)
    const speed = column(heads, Uint16Array, 1, SPEED_STEP)
    const place = column(heads, Uint16Array, 1, PLACE_STEP)
    return heads.map((_, k) => ({ position: position[k], rotation: rotation[k], speed: speed[k], place: place[k] }))
  }
  const ways = lines(header.laps)
  const sticks = column(header.laps, Int16Array, 4, STICK_STEP)
  const load = column(header.laps, Uint16Array, 1, LOAD_STEP)
  const others = lines(header.others)
  return {
    ...header,
    laps: header.laps.map((head, k) => ({ ...head, ...ways[k], sticks: sticks[k], load: load[k] })),
    others: header.others.map((head, k) => ({ ...head, ...others[k] })),
  }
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

/** The lap with the times, the way and the reasons that its camera line gives. */
export function asSeen(lap: Lap, line: Other | undefined): Lap {
  if (line?.kind !== 'camera') return lap
  const { ownGateTimes, length, topSpeed, causes } = line
  return { ...lap, gateTimes: ownGateTimes, time: ownGateTimes[7], length, topSpeed, causes }
}
