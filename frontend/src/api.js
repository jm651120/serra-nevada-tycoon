// Same-origin calls — Vite proxies /state, /control, /events to the FastAPI backend.

export async function fetchState() {
  const r = await fetch('/state')
  if (!r.ok) throw new Error(`/state ${r.status}`)
  return r.json()
}

export async function postLevers(body) {
  const r = await fetch('/control/levers', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`/control/levers ${r.status}`)
  return r.json()
}

export async function restartGame(body) {
  const r = await fetch('/control/restart', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`/control/restart ${r.status}`)
  return r.json()
}

async function post(path, body) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
  })
  return r.json()
}

export const buildPeak = () => post('/control/build_peak')
export const saveGame = (name) => post('/control/save', { name })
export const loadGame = (name) => post('/control/load', { name })

export async function fetchSaves() {
  const r = await fetch('/control/saves')
  if (!r.ok) return { saves: [] }
  return r.json()
}
