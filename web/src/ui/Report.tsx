import { X } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Clock } from '../scene/clock'
import { partDifferences, partTimes, sumOfBestParts } from '../scene/compare'
import { metres, partName, seconds, signedSeconds } from '../scene/format'
import type { Lap, Scene } from '../scene/load'

type Props = { scene: Scene; lap: Lap; best: Lap; clock: Clock; onPart: (part: number) => void; onClose: () => void }

export function Report({ scene, lap, best, clock, onPart, onClose }: Props) {
  const times = partTimes(lap)
  const differences = partDifferences(lap, best)
  const isBest = lap === best
  const largest = Math.max(0.001, ...differences.map(Math.abs))
  const bound = sumOfBestParts(scene.bestParts)
  const [now, setNow] = useState(0)
  useEffect(() => {
    // Exactly at a gate, the part before it counts, because a played part stops there.
    const show = () => setNow(Math.max(lap.gateTimes.findLastIndex((t) => t < clock.state.time - 1e-6), 0))
    show()
    return clock.subscribe(show)
  }, [lap, clock])
  return (
    <section className="side-panel" aria-labelledby="report-title">
      <div className="side-top">
        <h2 id="report-title">
          Flight {lap.flight}, lap {lap.number}
        </h2>
        <button className="icon-button" onClick={onClose} aria-label="Close">
          <X size={18} strokeWidth={1.5} />
        </button>
      </div>
      <p>{isBest ? `The best lap: ${seconds(lap.time)}.` : `${seconds(lap.time)}, that is ${signedSeconds(lap.time - best.time)} against the best lap.`}</p>

      <h3>{isBest ? 'Time from gate to gate' : 'Where the time goes'}</h3>
      <ol className="part-list">
        {differences.map((d, k) => (
          <li key={k}>
            <button aria-current={now === k || undefined} onClick={() => onPart(k + 1)}>
              <span>Gate {partName(k + 1).replace('-', ' to ')}</span>
              <b>{seconds(times[k])}</b>
              {!isBest && (
                <>
                  <em className={d > 0 ? 'loss' : 'gain'}>{signedSeconds(d, 3).replace(' s', '')}</em>
                  <i className={d > 0 ? 'loss' : 'gain'} style={{ transform: `scaleX(${Math.abs(d) / largest})` }} />
                </>
              )}
            </button>
          </li>
        ))}
      </ol>
      <p className="note">Select a part to see it. The numbers show where the time goes, not why.</p>

      <h3>The whole lap</h3>
      <dl>
        <dt>Top speed</dt>
        <dd>{lap.topSpeed.toFixed(1)} m/s</dd>
        <dt>Length</dt>
        <dd>{metres(lap.length)}</dd>
        {!isBest && (
          <>
            <dt>Length of the best lap</dt>
            <dd>{metres(best.length)}</dd>
          </>
        )}
      </dl>

      <h3>The best of each part</h3>
      <dl>
        <dt>Added together</dt>
        <dd>{seconds(bound)}</dd>
        <dt>Faster than the best lap by</dt>
        <dd>{seconds(best.time - bound)}</dd>
      </dl>
      <p className="note">Nobody flew this lap. It is the sum of the best times from gate to gate.</p>
    </section>
  )
}
