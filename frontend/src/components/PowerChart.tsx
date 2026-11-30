import { useTwin } from '../store'

const W = 300
const H = 110
const PAD = 4

const SERIES: { key: 'pv' | 'ev' | 'bess' | 'grid'; color: string; dash?: string }[] = [
  { key: 'pv', color: 'var(--c-pv)' },
  { key: 'ev', color: 'var(--c-ev)' },
  { key: 'grid', color: 'var(--c-grid)' },
  { key: 'bess', color: 'var(--c-bess)', dash: '4 3' },
]

export default function PowerChart() {
  const history = useTwin((x) => x.history)

  if (history.length < 2) {
    return <div className="chart-empty">积累数据中</div>
  }

  const values = history.flatMap((p) => [p.pv, p.ev, p.grid, p.bess, 0])
  const max = Math.max(120, ...values.map((v) => Math.abs(v))) * 1.08
  const x = (i: number) => PAD + (i / (history.length - 1)) * (W - PAD * 2)
  const y = (v: number) => H / 2 - (v / max) * (H / 2 - PAD)

  const path = (key: 'pv' | 'ev' | 'bess' | 'grid') =>
    history
      .map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(p[key]).toFixed(1)}`)
      .join(' ')

  const zero = y(0)

  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="chart-svg">
        <line x1={PAD} y1={zero} x2={W - PAD} y2={zero} stroke="var(--line-strong)" strokeWidth="1" />
        {[0.25, 0.75].map((f) => (
          <line
            key={f}
            x1={PAD}
            y1={PAD + f * (H - PAD * 2)}
            x2={W - PAD}
            y2={PAD + f * (H - PAD * 2)}
            stroke="var(--line)"
            strokeWidth="1"
          />
        ))}

        {SERIES.map((s) => (
          <path
            key={s.key}
            d={path(s.key)}
            fill="none"
            stroke={s.color}
            strokeWidth="1.4"
            strokeDasharray={s.dash}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </svg>

      <div className="chart-axis">
        <span>{Math.round(max)}</span>
        <span>0</span>
        <span>-{Math.round(max)}</span>
      </div>
    </div>
  )
}
