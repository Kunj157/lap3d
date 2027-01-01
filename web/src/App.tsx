import { useCallback, useEffect, useState } from 'react'
import { loadScene, type Scene } from './scene/load'
import { Replay } from './ui/Replay'

export function App() {
  const [scene, setScene] = useState<Scene | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    setError('')
    loadScene('./race.scene').then(setScene, (e: Error) => setError(e.message))
  }, [])
  useEffect(load, [load])

  if (error)
    return (
      <div className="status" role="alert">
        <p>{error}</p>
        <button className="text-button" onClick={load}>
          Try again
        </button>
      </div>
    )
  if (!scene) return <p className="status">Loading the laps</p>
  return <Replay scene={scene} />
}
