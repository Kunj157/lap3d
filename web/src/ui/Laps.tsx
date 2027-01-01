import { X } from 'lucide-react'
import { useState } from 'react'
import { seconds, signedSeconds } from '../scene/format'
import type { Scene } from '../scene/load'

type Props = { scene: Scene; chosen: number; onChoose: (index: number) => void; onClose: () => void }

export function Laps({ scene, chosen, onChoose, onClose }: Props) {
  const [byTime, setByTime] = useState(true)
  const rows = scene.laps.map((lap, index) => ({ lap, index }))
  if (byTime) rows.sort((a, b) => a.lap.time - b.lap.time)
  const best = scene.laps[scene.best]
  const widest = Math.max(...scene.laps.map((lap) => lap.time)) - best.time
  const flights = new Set(scene.laps.map((lap) => lap.flight)).size
  return (
    <section className="side-panel" aria-labelledby="laps-title">
      <div className="side-top">
        <h2 id="laps-title">{scene.laps.length} laps</h2>
        <button className="icon-button" onClick={onClose} aria-label="Close">
          <X size={18} strokeWidth={1.5} />
        </button>
      </div>
      <p>
        From {flights} flights by the pilot. Pick one to race it against the best lap.
      </p>
      <div className="segments" role="group" aria-label="Order">
        <button aria-pressed={byTime} onClick={() => setByTime(true)}>
          Fastest first
        </button>
        <button aria-pressed={!byTime} onClick={() => setByTime(false)}>
          By flight
        </button>
      </div>
      <ol className="lap-list">
        {rows.map(({ lap, index }) => (
          <li key={index}>
            <button aria-current={index === chosen || undefined} onClick={() => onChoose(index)}>
              <span>
                {lap.flight}, lap {lap.number}
              </span>
              <b>{seconds(lap.time)}</b>
              <em>{index === scene.best ? 'best' : signedSeconds(lap.time - best.time, 2).replace(' s', '')}</em>
              <i style={{ transform: `scaleX(${(lap.time - best.time) / widest})` }} />
            </button>
          </li>
        ))}
      </ol>
    </section>
  )
}
