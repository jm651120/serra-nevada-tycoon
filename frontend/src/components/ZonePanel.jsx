function ZoneCard({ z }) {
  const locked = z.unlocked === false
  const open = z.runs_open
  const windShut = !open && !locked && z.wind_kmh >= 60
  const status = locked ? 'LOCKED' : open ? 'OPEN' : windShut ? 'WIND-SHUT' : 'SHUT'
  const border = locked ? 'border-amber-800/40' : open ? 'border-emerald-800/60' : 'border-red-900/50'
  const statusColor = locked ? 'text-amber-400' : open ? 'text-emerald-400' : 'text-red-400'
  return (
    <div className={`rounded-lg border bg-slate-900/60 p-3 ${border} ${locked ? 'opacity-70' : ''}`}>
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-slate-200">{z.name}</span>
        <span className={`text-xs font-bold ${statusColor}`}>{status}</span>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-slate-400">
        <div>
          Snow: <span className="text-slate-200">{z.snow_kind}</span>
          {z.cannon_ran ? <span className="ml-1 text-sky-400">· cannons</span> : null}
        </div>
        <div>Quality: <span className="text-slate-200">{z.effective_snow}</span></div>
        <div>Temp: <span className="text-slate-200">{z.temp_c}°C</span></div>
        <div>
          Wind: <span className={z.wind_kmh >= 60 ? 'text-red-300' : 'text-slate-200'}>{z.wind_kmh} km/h</span>
        </div>
      </div>
    </div>
  )
}

export default function ZonePanel({ zones }) {
  const zs = zones ?? []
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-4">
      <div className="mb-3 text-sm font-medium text-slate-300">
        Zone Topology <span className="text-slate-600">— Lower Slopes vs High Peak</span>
      </div>
      {zs.length === 0 ? (
        <div className="text-sm text-slate-600">No zone data yet…</div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {zs.map((z) => (
            <ZoneCard key={z.key} z={z} />
          ))}
        </div>
      )}
    </div>
  )
}
