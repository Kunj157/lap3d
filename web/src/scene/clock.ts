export type Playback = {
  /** Seconds into the replay */
  time: number
  /** Seconds of the longer lap, where the replay loops */
  duration: number
  /** 1 is real time */
  rate: number
  playing: boolean
  /** Pause here, for one part. Null plays to the end */
  stopAt: number | null
}

/** Moves the replay on by `seconds` of real time. Loops at the end, pauses at stopAt. */
export function advance(state: Playback, seconds: number): Playback {
  if (!state.playing) return state
  const next = state.time + seconds * state.rate
  if (state.stopAt !== null && next >= state.stopAt)
    return { ...state, time: state.stopAt, playing: false, stopAt: null }
  if (next >= state.duration) return { ...state, time: next % state.duration }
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
    this.current = { ...this.current, ...patch }
    this.emit('change')
  }

  private emit(kind: 'tick' | 'change') {
    for (const listener of this.listeners) listener(this.current, kind)
  }
}
