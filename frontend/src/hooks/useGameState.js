import { useEffect, useState } from 'react'
import { fetchState } from '../api'

// Polls GET /state on an interval. The backend already keeps the per-day
// history, so the chart just reads state.history — no client-side accumulation.
export function useGameState(intervalMs = 1000) {
  const [state, setState] = useState(null)
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let alive = true
    let timer
    const tick = async () => {
      try {
        const s = await fetchState()
        if (!alive) return
        setState(s)
        setConnected(true)
      } catch {
        if (alive) setConnected(false)
      } finally {
        if (alive) timer = setTimeout(tick, intervalMs)
      }
    }
    tick()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [intervalMs])

  return { state, connected }
}
