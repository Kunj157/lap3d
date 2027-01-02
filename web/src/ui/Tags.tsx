import { useEffect, useRef } from 'react'
import type { Clock } from '../scene/clock'
import { signedSeconds } from '../scene/format'
import type { Lap, Line, Scene } from '../scene/load'
import type { Stage } from '../stage/Stage'
import { withoutOverlap } from './labels'

const ABOVE_GATE = 1.3 // m over the centre
const NEAR = 1.5 // m. A label on a nearer gate covers the view

type Props = { stage: Stage; scene: Scene; lap: Lap; rival: Line; camera: boolean; name: string; clock: Clock }

/** Labels over the gates and the pale drone. A passed gate shows the time against the rival there, but not against the camera line of the same lap. */
export function Tags({ stage, scene, lap, rival, camera, name, clock }: Props) {
  const layer = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const [ghost, ...gates] = [...layer.current!.children] as HTMLElement[]
    const put = (element: HTMLElement, at: { x: number; y: number } | null) => {
      element.style.visibility = at ? 'visible' : 'hidden'
      if (at) element.style.transform = `translate(${at.x}px, ${at.y}px) translate(-50%, -100%)`
    }
    stage.onDraw = () => {
      const { time } = clock.state
      const place = stage.ghostLabel
      const near = place && stage.onScreen(place.x, place.y, place.z)
      const spots = scene.gates.map(({ centre: [x, y, z] }) => {
        const at = stage.onScreen(x, y, z + ABOVE_GATE)
        return at && at.distance > NEAR ? at : null
      })
      const [ghostSpot, ...gateSpots] = withoutOverlap([near && near.distance > 0.8 ? near : null, ...spots])
      put(ghost, ghostSpot)
      scene.gates.forEach((gate, g) => {
        put(gates[g], gateSpots[g])
        // Gate 1 is the start and the end of the lap.
        const index = g === 0 && time >= lap.gateTimes[7] - 0.01 ? 7 : g
        const passed = lap !== rival && !camera && index > 0 && time >= lap.gateTimes[index] - 0.01
        const text = passed ? signedSeconds(lap.gateTimes[index] - rival.gateTimes[index], 2) : `Gate ${gate.number}`
        if (gates[g].textContent !== text) gates[g].textContent = text
      })
    }
    return () => {
      stage.onDraw = () => {}
    }
  }, [stage, scene, lap, rival, camera, clock])
  return (
    <div ref={layer} className="tags" aria-hidden="true">
      <span className="tag ghost">{name}</span>
      {scene.gates.map((gate) => (
        <span key={gate.number} className="tag" />
      ))}
    </div>
  )
}
