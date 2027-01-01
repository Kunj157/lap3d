import { useEffect, useRef } from 'react'
import type { Clock } from '../scene/clock'
import { timeDifference } from '../scene/compare'
import { signedSeconds } from '../scene/format'
import type { Lap } from '../scene/load'
import { between, placeAt } from '../scene/sample'

type Props = { lap: Lap; best: Lap; isBest: boolean; rate: number; clock: Clock }

/** The numbers of this moment. They change with each picture, so they do not go through React. */
export function Figures({ lap, best, isBest, rate, clock }: Props) {
  const time = useRef<HTMLElement>(null)
  const speed = useRef<HTMLElement>(null)
  const difference = useRef<HTMLElement>(null)
  useEffect(() => {
    const show = () => {
      const t = clock.state.time
      const { a, b, w } = between(lap, t, rate)
      time.current!.textContent = `${t.toFixed(2)} s`
      speed.current!.textContent = `${(lap.speed[a] * (1 - w) + lap.speed[b] * w).toFixed(1)} m/s`
      difference.current!.textContent = isBest ? 'Best lap' : signedSeconds(timeDifference(lap, best, placeAt(lap, t, rate), rate), 2)
    }
    show()
    return clock.subscribe(show)
  }, [lap, best, isBest, rate, clock])
  return (
    <>
      <p className="lap-figure">
        <span>
          Flight {lap.flight}, lap {lap.number}
        </span>
        <b ref={time} />
      </p>
      <p>
        <span>Speed</span>
        <b ref={speed} />
      </p>
      <p>
        <span>{isBest ? 'This is the' : 'Against the best'}</span>
        <b ref={difference} />
      </p>
    </>
  )
}
