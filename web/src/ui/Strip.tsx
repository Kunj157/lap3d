import { type PointerEvent, useEffect, useMemo, useRef } from 'react'
import type { Clock } from '../scene/clock'
import { distanceAt, partDifferences, partDistances, timeDifference } from '../scene/compare'
import { centimetres, signedSeconds } from '../scene/format'
import type { Lap, Line } from '../scene/load'
import { placeAt } from '../scene/sample'

type Props = { lap: Lap; rival: Line; camera: boolean; rate: number; clock: Clock; onSeek: (time: number) => void }

const STEPS = 300
const SMALLEST_RANGE = 0.1 // s, so that the best lap is a flat line and not noise
const KEY_STEP = 0.05 // s

/**
 * The scrub bar is the time lost against the rival, with the gates as marks.
 * For the camera line, it is the distance to the measured line, with the median of each part in cm.
 */
export function Strip({ lap, rival, camera, rate, clock, onSeek }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const head = useRef<HTMLElement>(null)
  const { area, line, zero } = useMemo(() => {
    const values = Array.from({ length: STEPS + 1 }, (_, i) => {
      const time = (i / STEPS) * lap.time
      return camera ? distanceAt(lap, rival, time, rate) : timeDifference(lap, rival, placeAt(lap, time, rate), rate)
    })
    const low = Math.min(0, ...values)
    const high = Math.max(SMALLEST_RANGE, ...values)
    const y = (v: number) => (94 - ((v - low) / (high - low)) * 88).toFixed(2)
    const points = values.map((v, i) => `${i},${y(v)}`).join('L')
    return { line: `M${points}`, area: `M0,${y(0)}L${points}L${STEPS},${y(0)}Z`, zero: y(0) }
  }, [lap, rival, camera, rate])
  const parts = camera ? partDistances(lap, rival, rate) : partDifferences(lap, rival)
  const worst = parts.indexOf(Math.max(...parts))

  useEffect(() => {
    const show = () => {
      const { time } = clock.state
      head.current!.style.transform = `translateX(${(time / lap.time) * 100}cqw)`
      box.current!.setAttribute('aria-valuenow', time.toFixed(2))
      box.current!.setAttribute('aria-valuetext', `${time.toFixed(2)} seconds`)
    }
    show()
    return clock.subscribe(show)
  }, [clock, lap])

  const seek = (e: PointerEvent) => {
    const r = box.current!.getBoundingClientRect()
    onSeek(Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * lap.time)
  }
  return (
    <div
      ref={box}
      className="strip"
      role="slider"
      tabIndex={0}
      aria-label="Time in the lap"
      aria-valuemin={0}
      aria-valuenow={0} // the effect above keeps it up to date
      aria-valuemax={Number(lap.time.toFixed(2))}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId)
        seek(e)
      }}
      onPointerMove={(e) => e.buttons && seek(e)}
      onKeyDown={(e) => {
        const now = clock.state.time
        const to = {
          ArrowLeft: now - KEY_STEP,
          ArrowRight: now + KEY_STEP,
          ArrowDown: now - KEY_STEP,
          ArrowUp: now + KEY_STEP,
          PageDown: now - KEY_STEP * 10,
          PageUp: now + KEY_STEP * 10,
          Home: 0,
          End: lap.time,
        }[e.key]
        if (to === undefined) return
        e.preventDefault()
        onSeek(Math.min(Math.max(to, 0), lap.time))
      }}
    >
      <svg viewBox={`0 0 ${STEPS} 100`} preserveAspectRatio="none" aria-hidden="true">
        <path d={area} className="curve-area" />
        <path d={`M0,${zero}H${STEPS}`} className="zero" />
        <path d={line} className="curve" />
      </svg>
      {lap.gateTimes.map((t, k) => (
        <i key={k} className="gate-mark" style={{ left: `${(t / lap.time) * 100}%` }} />
      ))}
      <div className="parts" aria-hidden="true">
        {parts.map((d, k) => (
          <span
            key={k}
            className={lap === rival ? undefined : k === worst ? 'worst' : d < -0.0005 ? 'gain' : undefined}
            style={{ width: `${((lap.gateTimes[k + 1] - lap.gateTimes[k]) / lap.time) * 100}%` }}
          >
            {lap === rival ? `${k + 1}-${((k + 1) % 7) + 1}` : camera ? centimetres(d) : signedSeconds(d, 2).replace(' s', '')}
          </span>
        ))}
      </div>
      <i ref={head} className="head" />
    </div>
  )
}
