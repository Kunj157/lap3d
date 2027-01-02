import { X } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Clock } from '../scene/clock'
import { partDifferences, partTimes, sumOfBestParts } from '../scene/compare'
import { metres, partName, seconds, signedSeconds } from '../scene/format'
import type { Cause, Lap, Scene } from '../scene/load'

const LOSS = 0.02 // s. The report explains a part that loses more, as in src/lap3d/causes.py
const TITLES: Record<Cause['kind'], [lost: string, won: string]> = {
  way: ['Longer way', 'Shorter way'],
  entry: ['Slow entry', 'Fast entry'],
  turn: ['Slower turn', 'Faster turn'],
  throttle: ['Less throttle', 'More throttle'],
}

type Props = { scene: Scene; lap: Lap; best: Lap; isBest: boolean; camera: boolean; clock: Clock; onPart: (part: number) => void; onMoment: (time: number) => void; onClose: () => void }

const MARGIN = 'Closest to a gate edge' // only from the motion capture
const pilotRows: [string, (lap: Lap) => string][] = [
  ['Top speed', (lap) => `${lap.topSpeed.toFixed(1)} m/s`],
  ['Way', (lap) => metres(lap.length)],
  ['Highest load', (lap) => `${lap.pilot.maxLoad.toFixed(1)} g`],
  ['Average throttle', (lap) => `${(lap.pilot.throttle * 100).toFixed(0)} %`],
  [MARGIN, (lap) => `${(lap.pilot.margin * 100).toFixed(0)} cm`],
  ['Stick travels per second', (lap) => lap.pilot.stickTravel.toFixed(1)],
]

export function Report({ scene, lap, best, isBest, camera, clock, onPart, onMoment, onClose }: Props) {
  const times = partTimes(lap)
  const differences = partDifferences(lap, best)
  const largest = Math.max(0.001, ...differences.map(Math.abs))
  const flight = scene.laps.filter((l) => l.flight === lap.flight).map((l) => l.time)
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
      {camera && <p className="note">This report comes from the camera and the recorder of the drone, without the motion capture.</p>}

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
            {d >= LOSS && (
              <ul>
                {lap.causes[k].map((cause) => (
                  <li key={cause.kind}>
                    <button className="cause" onClick={() => onMoment(cause.time)}>
                      <b>{TITLES[cause.kind][cause.seconds > 0 ? 0 : 1]}</b>
                      <em className={cause.seconds > 0 ? undefined : 'gain'}>
                        {cause.seconds > 0 ? 'about' : 'won about'} {Math.abs(cause.seconds).toFixed(2)} s
                      </em>
                      <span>{cause.text}</span>
                    </button>
                  </li>
                ))}
                {!lap.causes[k].some((cause) => cause.seconds > 0) && <li className="unclear">No clear cause</li>}
              </ul>
            )}
          </li>
        ))}
      </ol>
      <p className="note">
        {isBest
          ? 'Select a part to fly it.'
          : `Select a part to fly it, or a reason to see its moment. The reasons come from a comparison of all ${scene.laps.length} laps. They describe these laps and are not a proof.`}
      </p>

      <h3>The pilot</h3>
      <table>
        <thead>
          <tr>
            <th scope="col">Measure</th>
            <th scope="col">This lap</th>
            {!isBest && <th scope="col">Best lap</th>}
          </tr>
        </thead>
        <tbody>
          {pilotRows.filter(([name]) => !camera || name !== MARGIN).map(([name, show]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{show(lap)}</td>
              {!isBest && <td>{show(best)}</td>}
            </tr>
          ))}
        </tbody>
      </table>

      {!camera && (
        <>
          <h3>The flight</h3>
          <dl>
            <dt>Laps in flight {lap.flight}</dt>
            <dd>{flight.length}</dd>
            <dt>Fastest and slowest</dt>
            <dd>
              {Math.min(...flight).toFixed(2)} and {seconds(Math.max(...flight), 2)}
            </dd>
          </dl>

          <h3>The best of each part</h3>
          <dl>
            <dt>Added together</dt>
            <dd>{seconds(bound)}</dd>
            <dt>Faster than the best lap by</dt>
            <dd>{seconds(best.time - bound)}</dd>
          </dl>
          <p className="note">Nobody flew this lap. It is the sum of the best times from gate to gate.</p>
        </>
      )}
    </section>
  )
}
