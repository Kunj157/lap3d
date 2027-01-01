import { describe, expect, it } from 'vitest'
import { advance, Clock, END_WAIT, type Playback } from './clock'

const start: Playback = { time: 0, duration: 5, rate: 0.5, playing: true, stopAt: null, waited: 0 }

describe('advance', () => {
  it('moves the time at the playback rate', () => {
    expect(advance(start, 2).time).toBe(1)
  })

  it('does not move while paused', () => {
    expect(advance({ ...start, playing: false }, 2).time).toBe(0)
  })

  it('waits at the end, so that you can read the result, and starts again', () => {
    const end = advance({ ...start, time: 4.9, rate: 1 }, 0.3)
    expect(end).toMatchObject({ time: 5, playing: true })
    expect(advance(end, END_WAIT - 0.4).time).toBe(5)
    expect(advance(end, END_WAIT)).toMatchObject({ time: 0, playing: true, waited: 0 })
  })

  it('stops at stopAt and clears it', () => {
    const next = advance({ ...start, time: 1, rate: 1, stopAt: 1.5 }, 1)
    expect(next).toEqual({ ...start, time: 1.5, rate: 1, playing: false, stopAt: null })
  })
})

describe('Clock', () => {
  it('tells the listeners about ticks and changes', () => {
    const clock = new Clock(start)
    const kinds: string[] = []
    const stop = clock.subscribe((_, kind) => kinds.push(kind))
    clock.tick(1)
    clock.set({ playing: false })
    clock.tick(1)
    stop()
    clock.set({ rate: 1 })
    expect(kinds).toEqual(['tick', 'change', 'tick'])
    expect(clock.state.time).toBe(0.5)
  })
})
