import KpiCard from './KpiCard'

const eur = (n) => '€' + Math.round(n).toLocaleString()

export default function KpiBar({ state }) {
  const e = state?.economy
  const wd = state?.weather_detail
  const lastProfit = e?.last_day?.profit
  const zones = e?.zones ?? []
  const openCount = zones.filter((z) => z.runs_open).length
  const openNames = zones.filter((z) => z.runs_open).map((z) => z.name).join(', ')

  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <KpiCard
        label="Game Day"
        value={state ? state.game_day : '–'}
        sub={state ? `tick ${state.tick}` : ''}
      />
      <KpiCard
        label="Cash"
        value={e ? eur(e.cash) : '–'}
        accent={e && e.cash < 0 ? 'text-red-400' : 'text-emerald-300'}
      />
      <KpiCard
        label="Last Day Profit"
        value={lastProfit != null ? (lastProfit >= 0 ? '+' : '') + eur(lastProfit) : '–'}
        accent={lastProfit == null ? 'text-slate-100' : lastProfit >= 0 ? 'text-emerald-400' : 'text-red-400'}
      />
      <KpiCard
        label="Visitors"
        value={e ? e.visited_today : '–'}
        sub={e ? `${e.present_now} on mountain · ${e.passes_today} passes` : ''}
      />
      <KpiCard
        label="Zones open"
        value={e ? `${openCount}/${zones.length}` : '–'}
        accent={!e ? 'text-slate-100' : openCount > 0 ? 'text-emerald-400' : 'text-red-400'}
        sub={e ? openNames || 'all shut' : ''}
      />
      <KpiCard
        label="Weather"
        value={wd ? `${wd.temp_c}°C` : state?.weather ?? '–'}
        sub={wd ? `snow q ${wd.snow_quality} · wind ${wd.wind_kmh} km/h` : ''}
      />
    </div>
  )
}
