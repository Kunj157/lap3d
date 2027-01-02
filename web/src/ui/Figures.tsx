import { useEffect, useRef } from 'react'
import type { Clock } from '../scene/clock'
import { distanceAt, timeDifference } from '../scene/compare'
import { centimetres, signedSeconds } from '../scene/format'
import type { Lap, Line } from '../scene/load'
import { between, placeAt } from '../scene/sample'

type Props = { lap: Lap; rival: Line; camera: boolean; rate: number; clock: Clock }

/** The numbers of this moment. They change with each picture, so they do not go through React. */
export function Figures({ lap, rival, camera, rate, clock }: Props) {
  const time = useRef<HTMLElement>(null)
  const speed = useRef<HTMLElement>(null)
  const difference = useRef<HTMLElement>(null)
  useEffect(() => {
    const show = () => {
      const t = clock.state.time
      const { a, b, w } = between(lap, t, rate)
      time.current!.textContent = `${t.toFixed(2)} s`
      speed.current!.textContent = `${(lap.speed[a] * (1 - w) + lap.speed[b] * w).toFixed(1)} m/s`
      difference.current!.textContent = camera
        ? centimetres(distanceAt(lap, rival, t, rate))
        : lap === rival ? 'Best lap' : signedSeconds(timeDifference(lap, rival, placeAt(lap, t, rate), rate), 2)
    }
    show()
    return clock.subscribe(show)
  }, [lap, rival, camera, rate, clock])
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
        <span>{lap === rival ? 'This is the' : camera ? 'Camera off by' : 'Difference'}</span>
        <b ref={difference} />
      </p>
    </>
  )
}
