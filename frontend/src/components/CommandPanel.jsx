import { useEffect, useState } from 'react'
import { buildPeak, fetchSaves, loadGame, postLevers, restartGame, saveGame } from '../api'

function Field({ label, children }) {
  return (
    <div>
      <div className="mb-1 text-xs text-slate-400">{label}</div>
      {children}
    </div>
  )
}

function Section({ title, children }) {
  return (
    <div className="border-t border-slate-800 pt-3">
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</div>
      {children}
    </div>
  )
}

export default function CommandPanel({ economy }) {
  const [price, setPrice] = useState(40)
  const [marketing, setMarketing] = useState(0)
  const [cannons, setCannons] = useState(false)
  const [busy, setBusy] = useState(false)
  const [synced, setSynced] = useState(false)
  const [saveName, setSaveName] = useState('autosave')
  const [saves, setSaves] = useState([])

  useEffect(() => {
    if (economy && !synced) {
      setPrice(economy.lift_price ?? 40)
      setMarketing(economy.marketing_per_day ?? 0)
      setCannons(!!economy.cannons_owned)
      setSynced(true)
    }
  }, [economy, synced])

  const refreshSaves = async () => setSaves((await fetchSaves()).saves || [])
  useEffect(() => {
    refreshSaves()
  }, [])

  const body = () => ({ lift_price: Number(price), marketing_per_day: Number(marketing), cannons })
  const run = (fn) => async () => {
    setBusy(true)
    try {
      await fn()
    } finally {
      setBusy(false)
    }
  }

  const apply = run(() => postLevers(body()))
  const restart = run(() => restartGame(body()))
  const build = run(() => buildPeak())
  const save = run(async () => {
    await saveGame(saveName || 'autosave')
    await refreshSaves()
  })
  const load = run(() => loadGame(saveName || 'autosave'))

  const peakUnlocked = !!economy?.peak_unlocked
  const buildCost = economy?.peak_build_cost ?? 50000
  const cash = economy?.cash ?? 0
  const canAfford = cash >= buildCost

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
      <div className="mb-3 text-sm font-medium text-slate-300">Command Panel</div>

      <div className="space-y-4">
        <Field label={`Lift price  €${price}/day pass`}>
          <input type="range" min="20" max="90" step="1" value={price}
                 onChange={(e) => setPrice(e.target.value)} className="w-full accent-sky-400" />
        </Field>

        <Field label={`Marketing  €${Number(marketing).toLocaleString()}/day`}>
          <input type="range" min="0" max="4000" step="250" value={marketing}
                 onChange={(e) => setMarketing(e.target.value)} className="w-full accent-fuchsia-400" />
        </Field>

        <label className="flex items-center justify-between">
          <span className="text-sm text-slate-300">
            Snow cannons <span className="text-xs text-slate-500">(€20k capex)</span>
          </span>
          <button type="button" onClick={() => setCannons((v) => !v)}
                  className={`relative h-6 w-11 rounded-full transition-colors ${cannons ? 'bg-emerald-500' : 'bg-slate-700'}`}>
            <span className="absolute top-0.5 h-5 w-5 rounded-full bg-white transition-all"
                  style={{ left: cannons ? '1.375rem' : '0.125rem' }} />
          </button>
        </label>

        <div className="flex gap-2 pt-1">
          <button disabled={busy} onClick={apply}
                  className="flex-1 rounded-md bg-sky-500/90 px-3 py-2 text-sm font-medium text-slate-950 hover:bg-sky-400 disabled:opacity-50">
            Apply Levers
          </button>
          <button disabled={busy} onClick={restart}
                  className="flex-1 rounded-md border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50">
            Restart
          </button>
        </div>

        <Section title="Infrastructure">
          {peakUnlocked ? (
            <div className="rounded-md border border-emerald-800/50 bg-emerald-950/30 px-3 py-2 text-sm text-emerald-300">
              ✔ High Peak lift built
            </div>
          ) : (
            <button disabled={busy || !canAfford} onClick={build}
                    className="w-full rounded-md bg-amber-500/90 px-3 py-2 text-sm font-medium text-slate-950 hover:bg-amber-400 disabled:cursor-not-allowed disabled:opacity-50">
              Build the Peak Lift — €{buildCost.toLocaleString()}
              {!canAfford ? '  (insufficient cash)' : ''}
            </button>
          )}
        </Section>

        <Section title="Game">
          <div className="flex gap-2">
            <input value={saveName} onChange={(e) => setSaveName(e.target.value)} placeholder="save name"
                   className="min-w-0 flex-1 rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-200 outline-none focus:border-slate-500" />
            <button disabled={busy} onClick={save}
                    className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50">
              Save
            </button>
            <button disabled={busy} onClick={load}
                    className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50">
              Load
            </button>
          </div>
          {saves.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {saves.map((s) => (
                <button key={s.name} onClick={() => setSaveName(s.name)}
                        className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-400 hover:bg-slate-800">
                  {s.name}
                </button>
              ))}
            </div>
          )}
        </Section>
      </div>
    </div>
  )
}
