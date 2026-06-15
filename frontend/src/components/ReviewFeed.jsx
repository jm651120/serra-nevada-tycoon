function stars(n) {
  const r = Math.max(0, Math.min(5, n || 0))
  return '★'.repeat(r) + '☆'.repeat(5 - r)
}

function tone(rating) {
  if (rating >= 4) return { ring: 'border-emerald-700/50', text: 'text-emerald-300', star: 'text-emerald-400' }
  if (rating <= 2) return { ring: 'border-red-800/60', text: 'text-red-300', star: 'text-red-400' }
  return { ring: 'border-amber-700/40', text: 'text-amber-200', star: 'text-amber-300' }
}

export default function ReviewFeed({ reviews, live }) {
  return (
    <div className="flex h-full flex-col rounded-lg border border-slate-800 bg-slate-950/80">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
        <span className="font-mono text-xs uppercase tracking-wider text-slate-400">live review feed</span>
        <span className={`flex items-center gap-1.5 text-xs ${live ? 'text-emerald-400' : 'text-slate-600'}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${live ? 'animate-pulse bg-emerald-400' : 'bg-slate-600'}`} />
          {live ? 'connected' : 'offline'}
        </span>
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto p-3 font-mono text-xs">
        {reviews.length === 0 ? (
          <div className="p-6 text-center text-slate-600">No posts yet — guests are still on the slopes…</div>
        ) : (
          reviews.map((r) => {
            const t = tone(r.rating)
            return (
              <div key={r._id} className={`rounded border ${t.ring} bg-slate-900/40 px-3 py-2`}>
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">@{r.username}</span>
                  <span className={t.star}>{stars(r.rating)}</span>
                </div>
                <div className={`mt-1 leading-snug ${t.text}`}>{r.text}</div>
                <div className="mt-1 text-[10px] text-slate-600">
                  day {r.game_day}
                  {r.cached ? ' · cached' : ''}
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
