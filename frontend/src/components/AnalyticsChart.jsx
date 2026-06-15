import { useEffect, useRef, useState } from 'react'
import {
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

// Measure the container width ourselves (initial layout + window resize +
// ResizeObserver when available). This avoids depending solely on Recharts'
// ResponsiveContainer, which needs ResizeObserver to fire to draw anything.
function useContainerWidth() {
  const ref = useRef(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const measure = () => {
      if (ref.current) setWidth(ref.current.clientWidth)
    }
    measure()
    const raf = requestAnimationFrame(measure)
    window.addEventListener('resize', measure)
    let ro
    if (typeof ResizeObserver !== 'undefined' && ref.current) {
      ro = new ResizeObserver(measure)
      ro.observe(ref.current)
    }
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', measure)
      if (ro) ro.disconnect()
    }
  }, [])
  return [ref, width]
}

const HEIGHT = 300

export default function AnalyticsChart({ history }) {
  const data = history ?? []
  const [ref, width] = useContainerWidth()
  // Fall back to a sensible width so the chart still draws if measurement lags
  // (e.g. before ResizeObserver fires); the measured width takes over once known.
  const w = width || 700

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
      <div className="mb-3 text-sm font-medium text-slate-300">
        Cash vs. Daily Profit <span className="text-slate-600">— per game-day</span>
      </div>

      <div ref={ref} style={{ width: '100%' }}>
        {data.length === 0 ? (
          <div className="flex items-center justify-center text-sm text-slate-600" style={{ height: HEIGHT }}>
            Waiting for the first game-day to close…
          </div>
        ) : (
          <ComposedChart width={w} height={HEIGHT} data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
            <XAxis dataKey="day" stroke="#475569" fontSize={11} tickLine={false} axisLine={{ stroke: '#1e293b' }} />
            <YAxis
              yAxisId="cash"
              stroke="#38bdf8"
              fontSize={11}
              width={58}
              tickLine={false}
              axisLine={false}
              tickFormatter={(v) => `€${(v / 1000).toFixed(0)}k`}
            />
            <YAxis
              yAxisId="profit"
              orientation="right"
              stroke="#64748b"
              fontSize={11}
              width={48}
              tickLine={false}
              axisLine={false}
              tickFormatter={(v) => `${(v / 1000).toFixed(1)}k`}
            />
            <Tooltip
              contentStyle={{ background: '#0f172a', border: '1px solid #1e293b', borderRadius: 8, fontSize: 12 }}
              labelStyle={{ color: '#94a3b8' }}
              formatter={(v, n) => [`€${Math.round(v).toLocaleString()}`, n]}
              labelFormatter={(d) => `Day ${d}`}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <ReferenceLine yAxisId="profit" y={0} stroke="#334155" />
            <Bar yAxisId="profit" dataKey="profit" name="Daily Profit" radius={[2, 2, 0, 0]}>
              {data.map((d, i) => (
                <Cell key={i} fill={d.profit >= 0 ? '#34d399' : '#f87171'} />
              ))}
            </Bar>
            <Line yAxisId="cash" type="monotone" dataKey="cash" name="Cash" stroke="#38bdf8" strokeWidth={2} dot={false} />
          </ComposedChart>
        )}
      </div>
    </div>
  )
}
