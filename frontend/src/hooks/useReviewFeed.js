import { useEffect, useRef, useState } from 'react'

// Subscribes to the /events WebSocket and keeps the most recent `max` reviews.
// Auto-reconnects if the socket drops.
export function useReviewFeed(max = 60) {
  const [reviews, setReviews] = useState([])
  const [live, setLive] = useState(false)
  const idRef = useRef(0)

  useEffect(() => {
    let ws
    let retry
    let closed = false

    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${location.host}/events`)
      ws.onopen = () => setLive(true)
      ws.onmessage = (e) => {
        const r = JSON.parse(e.data)
        r._id = idRef.current++
        setReviews((prev) => [r, ...prev].slice(0, max))
      }
      ws.onerror = () => ws.close()
      ws.onclose = () => {
        setLive(false)
        if (!closed) retry = setTimeout(connect, 1500)
      }
    }
    connect()

    return () => {
      closed = true
      clearTimeout(retry)
      if (ws) {
        ws.onclose = null
        ws.close()
      }
    }
  }, [max])

  return { reviews, live }
}
