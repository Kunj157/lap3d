import { Info, List, Pause, Play, Rotate3d, Timer } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { Clock } from '../scene/clock'
import { speedDomain, speedGradient } from '../scene/colour'
import { nearestToMedian } from '../scene/compare'
import { asSeen, type Line, type Scene } from '../scene/load'
import { Stage, type View } from '../stage/Stage'
import { About } from './About'
import { Figures } from './Figures'
import { Laps } from './Laps'
import { Report } from './Report'
import { Sticks } from './Sticks'
import { Strip } from './Strip'
import { Tags } from './Tags'

const VIEWS: { id: View; label: string }[] = [
  { id: 'chase', label: 'Chase' },
  { id: 'cockpit', label: 'Cockpit' },
  { id: 'side', label: 'Side' },
  { id: 'track', label: 'Track' },
]
const SPEEDS = [1, 0.5, 0.25, 0.1]
const BESIDE = '(min-width: 1180px)' // the side panel has its own place next to the stage

/** What the pale drone is: the best lap, the calculated lap, or the chosen lap as the camera sees it */
type Against = 'best' | 'fastest' | 'camera'
type Panel = 'laps' | 'report' | null

const watchWidth = (call: () => void) => {
  const query = matchMedia(BESIDE)
  query.addEventListener('change', call)
  return () => query.removeEventListener('change', call)
}

export function Replay({ scene }: { scene: Scene }) {
  const host = useRef<HTMLDivElement>(null)
  const stage = useRef<Stage | null>(null)
  const bar = useRef<HTMLElement>(null)
  const beside = useRef<HTMLDivElement>(null)
  const about = useRef<HTMLDialogElement>(null)
  const nav = useRef<Record<'laps' | 'report', HTMLButtonElement | null>>({ laps: null, report: null })
  const [drawn, setDrawn] = useState<Stage | null>(null)
  const [chosen, setChosen] = useState(() => nearestToMedian(scene.laps.map((lap) => lap.time)))
  const [view, setView] = useState<View | 'free'>('chase')
  const [turning, setTurning] = useState(false)
  const [panel, setPanel] = useState<Panel>(() => (matchMedia(BESIDE).matches ? 'laps' : null))
  const lastPanel = useRef(panel)
  const hasRoom = useSyncExternalStore(watchWidth, () => matchMedia(BESIDE).matches)
  const covers = panel !== null && !hasRoom // the panel lies over the whole page
  const [failed, setFailed] = useState(false)
  const [lost, setLost] = useState(false)
  const [attempt, setAttempt] = useState(0) // a new number makes a new stage
  const [reduced] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [clock] = useState(
    () =>
      new Clock({
        time: 0,
        duration: scene.laps[chosen].time,
        rate: 0.5,
        playing: !reduced,
        stopAt: null,
        waited: 0,
      }),
  )
  const [playing, setPlaying] = useState(clock.state.playing)
  const [speed, setSpeed] = useState(clock.state.rate)
  const domain = useMemo(() => speedDomain(scene.laps.map((lap) => lap.speed)), [scene])
  const lap = scene.laps[chosen]
  const best = scene.laps[scene.best]
  const fastest = scene.others.find((other) => other.kind === 'fastest')
  const [against, setAgainst] = useState<Against>('best')
  const cameraLine = (index: number) => scene.others.find((other) => other.kind === 'camera' && other.lap === index)
  const rivals = (index: number): Partial<Record<Against, Line>> => ({ best, fastest, camera: cameraLine(index) })
  const seen = cameraLine(chosen)
  const rival: Line = rivals(chosen)[against] ?? best
  const calculated = rival === fastest
  const camera = rival === seen
  const reported = useMemo(() => (camera ? asSeen(lap, seen) : lap), [camera, lap, seen])
  const reportedBest = camera ? asSeen(best, cameraLine(scene.best)) : best

  useEffect(() => {
    let s: Stage
    try {
      s = new Stage(host.current!, scene, chosen, rival)
    } catch (error) {
      console.error(error)
      return setFailed(true)
    }
    stage.current = s
    setDrawn(s)
    if (import.meta.env.DEV) Object.assign(window, { stage: s, clock })
    s.onFreeView = () => setView('free')
    s.onLost = (gone) => {
      setLost(gone)
      if (gone) clock.set({ playing: false })
      else setAttempt((n) => n + 1)
    }
    if (view === 'free') setView('chase')
    else if (view !== 'chase') s.setView(view)
    const unsubscribe = clock.subscribe((state, kind) => {
      s.setTime(state.time)
      if (kind === 'change') {
        setPlaying(state.playing)
        setSpeed(state.rate)
      }
    })
    s.setTime(clock.state.time)
    let id = 0
    let before = performance.now()
    const tick = (now: number) => {
      if (clock.state.playing) clock.tick(Math.min(Math.max(now - before, 0), 100) / 1000)
      before = now
      s.render(now)
      id = requestAnimationFrame(tick)
    }
    id = requestAnimationFrame(tick)
    const watch = new ResizeObserver(() =>
      s.resize({ bottom: bar.current!.offsetHeight, right: matchMedia(BESIDE).matches ? beside.current!.offsetWidth : 0 }),
    )
    for (const element of [host, bar, beside]) watch.observe(element.current!)
    return () => {
      unsubscribe()
      cancelAnimationFrame(id)
      watch.disconnect()
      s.stopTurn()
      s.dispose()
    }
    // `chosen`, `rival` and `view` are only the first values here. The stage gets later changes without a new start.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, clock, attempt])

  const toggle = useCallback(() => {
    stage.current?.stopTurn()
    const { playing, time, duration } = clock.state
    clock.set({ playing: !playing, stopAt: null, time: !playing && time >= duration ? 0 : time })
  }, [clock])

  useEffect(() => {
    if (covers) beside.current?.querySelector('button')?.focus()
  }, [covers, panel])

  // The button that had the focus is gone with the panel, so the focus goes back to the button that opens it.
  useEffect(() => {
    const closed = panel === null ? lastPanel.current : null
    lastPanel.current = panel
    if (closed && document.activeElement === document.body) nav.current[closed]?.focus()
  }, [panel])

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (about.current?.open) return
      if (e.code === 'Escape') return setPanel(null)
      if (e.code !== 'Space' || (e.target as HTMLElement).closest('button, a')) return
      e.preventDefault()
      toggle()
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [toggle])

  /** On a small screen the panel covers the stage, so it closes before something happens there. */
  const closeOver = () => {
    if (covers) setPanel(null)
  }
  const choose = (index: number) => {
    closeOver()
    stage.current?.stopTurn()
    const next = rivals(index)[against]
    if (!next) setAgainst('best') // only some laps have a camera line
    stage.current?.setChosen(index, next ?? best)
    setChosen(index)
    clock.set({ time: 0, duration: scene.laps[index].time, stopAt: null, playing: true })
  }
  const race = (name: Against) => {
    stage.current?.setChosen(chosen, rivals(chosen)[name] ?? best)
    setAgainst(name)
  }
  const look = (v: View) => {
    stage.current?.setView(v)
    setView(v)
  }
  const seek = useCallback(
    (time: number) => {
      stage.current?.stopTurn()
      clock.set({ time, playing: false, stopAt: null })
    },
    [clock],
  )
  const playPart = (part: number) => {
    closeOver()
    stage.current?.stopTurn()
    clock.set({ time: lap.gateTimes[part - 1], stopAt: lap.gateTimes[part], playing: true })
  }
  const showMoment = (time: number) => {
    closeOver()
    seek(time)
  }
  const lookAround = () => {
    if (turning) return stage.current?.stopTurn()
    clock.set({ playing: false })
    setTurning(true)
    setView('free')
    stage.current?.lookAround(() => setTurning(false))
  }

  if (failed)
    return (
      <p className="status" role="alert">
        {attempt > 0
          ? 'The 3D view did not come back. Load the page again, or close other tabs first'
          : 'This page needs WebGL 2 to draw the laps, and this browser does not have it'}
      </p>
    )
  return (
    <main className={panel ? 'with-panel' : undefined}>
      <div ref={host} className="stage" inert={covers} />
      {lost && (
        <div className="status lost" role="alert">
          <p>The browser stopped the 3D view</p>
          <button
            className="text-button"
            onClick={() => {
              setLost(false)
              setAttempt((n) => n + 1)
            }}
          >
            Show it again
          </button>
        </div>
      )}
      {drawn && !lost && <Tags stage={drawn} scene={scene} lap={lap} rival={rival} camera={camera} name={camera ? 'Seen by the camera' : calculated ? 'Calculated lap' : 'Best lap'} clock={clock} />}
      <header inert={covers}>
        <div>
          <h1>lap3d</h1>
          <p>
            {scene.madeUp ? 'Made-up laps, for a test of this page' : 'Real drone race laps against the best one'}
            <span>. Drag to turn the camera</span>
          </p>
        </div>
        <nav>
          <button
            ref={(element) => void (nav.current.laps = element)}
            className="text-button"
            aria-expanded={panel === 'laps'}
            onClick={() => setPanel((p) => (p === 'laps' ? null : 'laps'))}
          >
            <List size={16} strokeWidth={1.5} />
            Laps
          </button>
          <button
            ref={(element) => void (nav.current.report = element)}
            className="text-button"
            aria-expanded={panel === 'report'}
            onClick={() => setPanel((p) => (p === 'report' ? null : 'report'))}
          >
            <Timer size={16} strokeWidth={1.5} />
            Report
          </button>
          <button className="text-button" aria-label="How it works" onClick={() => about.current?.showModal()}>
            <Info size={16} strokeWidth={1.5} />
            <span>How it works</span>
          </button>
        </nav>
      </header>

      <section ref={bar} className="panel" aria-label="Replay" inert={covers}>
        <Sticks lap={lap} best={rival !== best || lap === best ? null : best} rate={scene.rate} clock={clock} />
        <div className="figures">
          <Figures lap={lap} rival={rival} camera={camera} rate={scene.rate} clock={clock} />
          {!reduced && (
            <button className="turn" aria-label={turning ? 'Stop' : 'Look around the drone'} onClick={lookAround}>
              <Rotate3d size={18} strokeWidth={1.5} />
              <span>{turning ? 'Stop' : 'Look around the drone'}</span>
            </button>
          )}
        </div>
        <div className="play">
          <button className="icon-button" onClick={toggle} aria-label={playing ? 'Pause' : 'Play'}>
            {playing ? <Pause size={18} strokeWidth={1.5} /> : <Play size={18} strokeWidth={1.5} />}
          </button>
          <Strip lap={lap} rival={rival} camera={camera} rate={scene.rate} clock={clock} onSeek={seek} />
          <button
            className="speed"
            onClick={() => clock.set({ rate: SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length] })}
            aria-label={`Replay speed ${speed}, change`}
          >
            {speed}x
          </button>
        </div>
        <div className="options">
          <div className="segments" role="group" aria-label="Camera">
            {VIEWS.map((v) => (
              <button key={v.id} aria-pressed={view === v.id} onClick={() => look(v.id)}>
                {v.label}
              </button>
            ))}
          </div>
          {(fastest || seen) && (
            <div className={seen ? 'segments three' : 'segments'} role="group" aria-label="Race against">
              <button aria-pressed={rival === best} onClick={() => race('best')}>
                Best lap<span>, {best.time.toFixed(2)} s</span>
              </button>
              {fastest && (
                <button aria-pressed={calculated} onClick={() => race('fastest')}>
                  Calculated<span>, {fastest.time.toFixed(2)} s</span>
                </button>
              )}
              {seen && (
                <button aria-pressed={camera} title="The line from the camera of the drone, against the measured one" onClick={() => race('camera')}>
                  Camera
                </button>
              )}
            </div>
          )}
          <div className="legend">
            <span>{domain[0]}</span>
            <i style={{ background: speedGradient }} />
            <span>{domain[1]} m/s</span>
          </div>
        </div>
      </section>

      <div ref={beside} className="beside">
        {panel === 'laps' && <Laps scene={scene} chosen={chosen} onChoose={choose} onClose={() => setPanel(null)} />}
        {panel === 'report' && (
          <Report scene={scene} lap={reported} best={reportedBest} isBest={lap === best} camera={camera} clock={clock} onPart={playPart} onMoment={showMoment} onClose={() => setPanel(null)} />
        )}
      </div>
      <About dialog={about} />
    </main>
  )
}
