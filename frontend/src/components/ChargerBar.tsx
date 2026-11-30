import { clamp } from '../format'
import { useTwin } from '../store'
import type { ChargerState } from '../types'

const EMPTY: ChargerState[] = []

const PHASE: Record<string, { text: string; color: string }> = {
  idle: { text: '空闲', color: 'var(--faint)' },
  arriving: { text: '进站中', color: 'var(--warn)' },
  charging: { text: '充电中', color: 'var(--ok)' },
  done: { text: '已充满', color: 'var(--warn)' },
  fault: { text: '故障', color: 'var(--bad)' },
}

export default function ChargerBar() {
  const chargers = useTwin((x) => x.state?.chargers) ?? EMPTY

  return (
    <footer className="charger-bar">
      {chargers.map((c) => (
        <ChargerCard key={c.id} c={c} />
      ))}
    </footer>
  )
}

function ChargerCard({ c }: { c: ChargerState }) {
  const phase = PHASE[c.state] ?? PHASE.idle
  const s = c.session
  const pct = s ? clamp(s.progress) : 0

  return (
    <div className={`charger-card${c.state === 'charging' ? ' active' : ''}`}>
      <div className="cc-head">
        <span className="cc-id">{c.id}</span>
        <span className="cc-state" style={{ color: phase.color }}>
          {phase.text}
        </span>
      </div>

      <div className="cc-power">
        {c.p.toFixed(0)}
        <em>kW</em>
        <span className="cc-rated">/ {c.rated_kw.toFixed(0)}</span>
      </div>

      {s ? (
        <>
          <div className="cc-car">
            <strong>{s.plate}</strong>
            <span>{s.model}</span>
          </div>
          <div className="cc-soc">
            <div className="cc-soc-bar">
              <i style={{ width: `${pct * 100}%` }} />
              <b style={{ left: `${clamp(s.soc_target) * 100}%` }} />
            </div>
            <div className="cc-soc-text">
              <span>{(s.soc * 100).toFixed(0)}%</span>
              <span>目标 {(s.soc_target * 100).toFixed(0)}%</span>
              <span>{s.energy_kwh.toFixed(1)} kWh</span>
            </div>
          </div>
        </>
      ) : (
        <div className="cc-idle">当前无车 · {c.rated_kw.toFixed(0)} kW 可用</div>
      )}
    </div>
  )
}
