export type Playback = {
  /** Seconds into the replay */
  time: number
  /** Seconds of the lap, where the replay starts again */
  duration: number
  /** 1 is real time */
  rate: number
  playing: boolean
  /** Pause here, for one part. Null plays to the end */
  stopAt: number | null
  /** Seconds of real time that the replay already waits at the end */
  waited: number
}

export const END_WAIT = 1.2 // s, time to read the result before the lap starts again

/** Moves the replay on by `seconds` of real time. Waits at the end and starts again, pauses at stopAt. */
export function advance(state: Playback, seconds: number): Playback {
  if (!state.playing) return state
  const next = state.time + seconds * state.rate
  if (state.stopAt !== null && next >= state.stopAt)
    return { ...state, time: state.stopAt, playing: false, stopAt: null }
  if (next >= state.duration) {
    const waited = state.waited + seconds
    return waited < END_WAIT ? { ...state, time: state.duration, waited } : { ...state, time: 0, waited: 0 }
  }
  return { ...state, time: next }
}

export type Listener = (state: Playback, kind: 'tick' | 'change') => void

/** Holds the replay time. A tick only moves the time, so the page can update the numbers without a React render. */
export class Clock {
  private current: Playback
  private readonly listeners = new Set<Listener>()

  constructor(initial: Playback) {
    this.current = initial
  }

  get state(): Playback {
    return this.current
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  tick(seconds: number) {
    const was = this.current.playing
    this.current = advance(this.current, seconds)
    this.emit(this.current.playing === was ? 'tick' : 'change')
  }

  set(patch: Partial<Playback>) {
    this.current = { ...this.current, waited: 0, ...patch }
    this.emit('change')
  }

  private emit(kind: 'tick' | 'change') {
    for (const listener of this.listeners) listener(this.current, kind)
  }
}
