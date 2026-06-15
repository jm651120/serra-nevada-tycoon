import { useGameState } from './hooks/useGameState'
import { useReviewFeed } from './hooks/useReviewFeed'
import KpiBar from './components/KpiBar'
import ZonePanel from './components/ZonePanel'
import AnalyticsChart from './components/AnalyticsChart'
import ReviewFeed from './components/ReviewFeed'
import CommandPanel from './components/CommandPanel'

export default function App() {
  const { state, connected } = useGameState(1000)
  const { reviews, live } = useReviewFeed(60)

  return (
    <div className="min-h-screen bg-[#0a0e14] text-slate-200">
      <header className="flex items-center justify-between border-b border-slate-800 px-6 py-3">
        <div>
          <h1 className="text-base font-semibold tracking-tight">
            Serra Nevada Tycoon — Manager's Terminal
          </h1>
          <p className="text-xs text-slate-500">live resort analytics · LLM-narrated guests</p>
        </div>
        <div className="flex items-center gap-4 text-xs text-slate-500">
          <span>weather: {state?.weather ?? '–'}</span>
          <span className={`flex items-center gap-1.5 ${connected ? 'text-emerald-400' : 'text-red-400'}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${connected ? 'bg-emerald-400' : 'bg-red-400'}`} />
            {connected ? 'backend online' : 'backend offline'}
          </span>
        </div>
      </header>

      <main className="grid grid-cols-1 gap-4 p-4 xl:grid-cols-[1fr_360px]">
        <div className="space-y-4">
          <KpiBar state={state} />
          <ZonePanel zones={state?.economy?.zones} />
          <AnalyticsChart history={state?.history} />
          <CommandPanel economy={state?.economy} />
        </div>
        <div className="xl:sticky xl:top-4 xl:h-[calc(100vh-6.5rem)]">
          <ReviewFeed reviews={reviews} live={live} />
        </div>
      </main>
    </div>
  )
}
