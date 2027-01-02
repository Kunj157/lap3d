import { useCallback, useEffect, useState } from 'react'
import { loadScene, type Scene } from './scene/load'
import type { Replay as ReplayType } from './ui/Replay'

/**
 * The 3D code is a file of its own. It loads at the same time as the laps.
 * The number is the one in LAP3D002, so that new code never gets an old file from the memory of the browser.
 */
const loadPage = () => Promise.all([loadScene('./race.scene?format=2'), import('./ui/Replay')])

export function App() {
  const [page, setPage] = useState<{ scene: Scene; Replay: typeof ReplayType } | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    setError('')
    loadPage().then(
      ([scene, { Replay }]) => setPage({ scene, Replay }),
      (e: Error) => {
        console.error(e)
        setError('The laps did not load. Check the connection and try again')
      },
    )
  }, [])
  useEffect(load, [load])

  if (error)
    return (
      <div className="status" role="alert">
        <p>{error}</p>
        {/* A browser remembers a code file that failed, so only a full reload gets it again. */}
        <button className="text-button" onClick={() => location.reload()}>
          Try again
        </button>
      </div>
    )
  if (!page) return <p className="status">Loading the laps</p>
  return <page.Replay scene={page.scene} />
}
