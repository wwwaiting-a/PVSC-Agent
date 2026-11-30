import { useEffect } from 'react'
import { api } from '../api'
import { clamp } from '../format'
import { useTwin, type Point } from '../store'
import PowerChart from './PowerChart'

function Card(props: {
  label: string
  value: string
  unit: string
  sub?: string
  ratio?: number
  danger?: boolean
}) {
  const { label, value, unit, sub, ratio, danger } = props
  return (
    <div className={`kpi-card${danger ? ' danger' : ''}`}>
      <span className="kpi-label">{label}</span>
      <div className="kpi-value">
        {value}
        <em>{unit}</em>
      </div>
      {ratio !== undefined && (
        <div className="kpi-bar">
          <i style={{ width: `${clamp(ratio) * 100}%` }} />
        </div>
      )}
      {sub && <span className="kpi-sub">{sub}</span>}
    </div>
  )
}

export default function KpiRail() {
  const s = useTwin((x) => x.state)
  const seed = useTwin((x) => x.seedHistory)

  useEffect(() => {
    api
      .series(['p_pv', 'p_ev', 'p_bess', 'p_grid'], 240)
      .then((res) => {
        const m = new Map<string, Point>()
        const put = (t: string, k: keyof Point, v: number) => {
          const row = m.get(t) ?? { t, pv: 0, ev: 0, bess: 0, grid: 0 }
          ;(row[k] as number) = v
          m.set(t, row)
        }
        ;(res.p_pv ?? []).forEach(([t, v]) => put(t, 'pv', v))
        ;(res.p_ev ?? []).forEach(([t, v]) => put(t, 'ev', v))
        ;(res.p_bess ?? []).forEach(([t, v]) => put(t, 'bess', v))
        ;(res.p_grid ?? []).forEach(([t, v]) => put(t, 'grid', v))
        seed([...m.values()].sort((a, b) => a.t.localeCompare(b.t)))
      })
      .catch(() => {})
  }, [seed])

  if (!s) {
    return (
      <aside className="rail left">
        <div className="panel skeleton">等待孪生数据</div>
      </aside>
    )
  }

  const loadPct = s.station.load_rate * 100
  return (
    <aside className="rail left">
      <div className="kpi-grid">
        <Card
          label="光伏出力"
          value={s.pv.p.toFixed(0)}
          unit="kW"
          ratio={s.pv.p / s.pv.kwp}
          sub={`辐照 ${s.pv.irradiance.toFixed(0)} W/m²`}
        />
        <Card
          label="充电负荷"
          value={s.ev.p.toFixed(0)}
          unit="kW"
          ratio={s.ev.p / 720}
          sub={`${s.ev.active} 枪充电 · ${s.ev.queue} 车排队`}
        />
        <Card
          label="储能 SOC"
          value={(s.bess.soc * 100).toFixed(1)}
          unit="%"
          ratio={s.bess.soc}
          sub={`${s.bess.p > 0 ? '放电' : s.bess.p < 0 ? '充电' : '待机'} ${Math.abs(s.bess.p).toFixed(0)} kW`}
        />
        <Card
          label="关口功率"
          value={`${s.station.p_grid > 0 ? '+' : ''}${s.station.p_grid.toFixed(0)}`}
          unit="kW"
          ratio={Math.abs(s.station.p_grid) / s.station.transformer_kw}
          sub={`购电 ${s.station.import_energy_today.toFixed(0)} · 上网 ${s.station.export_energy_today.toFixed(0)} kWh`}
        />
        <Card
          label="今日电费"
          value={s.station.cost_today.toFixed(0)}
          unit="元"
          sub={`需量峰值 ${s.station.peak_demand.toFixed(0)} kW`}
        />
        <Card
          label="变压器负载"
          value={loadPct.toFixed(0)}
          unit="%"
          ratio={s.station.load_rate}
          danger={loadPct > 95}
          sub={`额定 ${s.station.transformer_kw.toFixed(0)} kW`}
        />
      </div>

      <div className="panel chart-panel">
        <div className="panel-head">
          <h2>功率曲线</h2>
          <span>近 40 分钟</span>
        </div>
        <PowerChart />
      </div>
    </aside>
  )
}
