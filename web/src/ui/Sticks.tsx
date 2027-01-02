import { useEffect, useRef } from 'react'
import type { Clock } from '../scene/clock'
import type { Lap } from '../scene/load'
import { between } from '../scene/sample'
import { stickSpot } from './stickSpot'

type Props = { lap: Lap; best: Lap | null; rate: number; clock: Clock }

const TRAIL = 0.25 // s
const TRAIL_STEPS = 12

/** The two sticks of the radio, as the pilot moves them at this moment, and the load on the drone. */
export function Sticks({ lap, best, rate, clock }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const load = useRef<HTMLElement>(null)
  useEffect(() => {
    const boxes = [...root.current!.querySelectorAll('svg')].map((svg, k) => ({
      side: k === 0 ? ('left' as const) : ('right' as const),
      trail: svg.querySelector('polyline')!,
      other: svg.querySelector('.stick-best'), // null: nothing to compare with
      dot: svg.querySelector('.stick-dot')!,
    }))
    const show = () => {
      const { time } = clock.state
      for (const { side, trail, other, dot } of boxes) {
        const points = Array.from({ length: TRAIL_STEPS + 1 }, (_, k) =>
          stickSpot(lap, time - TRAIL * (1 - k / TRAIL_STEPS), rate, side).join(','),
        )
        trail.setAttribute('points', points.join(' '))
        const put = (circle: Element, [x, y]: string[]) => {
          circle.setAttribute('cx', x)
          circle.setAttribute('cy', y)
        }
        put(dot, stickSpot(lap, time, rate, side))
        if (other && best) put(other, stickSpot(best, time, rate, side))
      }
      const { a, b, w } = between(lap, time, rate)
      load.current!.textContent = `${(lap.load[a] * (1 - w) + lap.load[b] * w).toFixed(1)} g`
    }
    show()
    return clock.subscribe(show)
  }, [lap, best, rate, clock])
  return (
    <div ref={root} className="sticks" aria-hidden="true">
      {['Yaw, throttle', 'Roll, pitch'].map((name) => (
        <figure key={name}>
          <svg viewBox="-50 -50 100 100">
            <path d="M-50,0H50M0,-50V50" />
            <polyline />
            {best && <circle className="stick-best" r="5" />}
            <circle className="stick-dot" r="7" />
          </svg>
          <figcaption>{name}</figcaption>
        </figure>
      ))}
      <p>
        <b ref={load} />
        <span>Load</span>
      </p>
    </div>
  )
}
