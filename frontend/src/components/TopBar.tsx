import { useEffect, useState } from 'react'
import { api } from '../api'
import { fmtClock, fmtDate } from '../format'
import { useTwin } from '../store'

const SPEEDS = [1, 10, 60, 300]

export default function TopBar() {
  const s = useTwin((x) => x.state)
  const connected = useTwin((x) => x.connected)
  const [speed, setSpeed] = useState(60)
  const [paused, setPaused] = useState(false)

  useEffect(() => {
    if (!s) return
    setSpeed(s.clock.speed)
    setPaused(s.clock.paused)
  }, [s?.clock.speed, s?.clock.paused])

  const pick = async (v: number) => {
    setSpeed(v)
    await api.setSpeed(v)
  }
  const toggle = async () => {
    setPaused((p) => !p)
    await api.setPaused(!paused)
  }

  const period = s?.tariff.period ?? 'flat'
  const price = s?.tariff.price ?? 0

  return (
    <header className="topbar">
      <div className="brand">
        <h1>光储充一体化充电站</h1>
        <p>数字孪生 · 站级运行监视</p>
      </div>

      <div className="clock">
        <span className="clock-time">{s ? fmtClock(s.t_virtual) : '--:--:--'}</span>
        <span className="clock-date">{s ? fmtDate(s.t_virtual) : ''}</span>
        <span className={`tariff tariff-${period}`}>
          {s?.tariff.label}段 {price.toFixed(2)} 元/kWh
        </span>
      </div>

      <div className="toolbar">
        <div className="speeds dispatch">
          <button
            className={s?.dispatch?.mode !== 'plan' ? 'on' : ''}
            onClick={() => api.setDispatch('rule')}
            title="只看当前电价的规则调度"
          >
            规则
          </button>
          <button
            className={s?.dispatch?.mode === 'plan' ? 'on' : ''}
            onClick={() => api.setDispatch('plan')}
            title="跟随日前 LP 计划（96 段 × 15 分钟）"
          >
            LP 计划
          </button>
        </div>
        <div className="speeds">
          {SPEEDS.map((v) => (
            <button key={v} className={speed === v ? 'on' : ''} onClick={() => pick(v)}>
              {v}×
            </button>
          ))}
        </div>
        <button className={`pause ${paused ? 'on' : ''}`} onClick={toggle}>
          {paused ? '继续' : '暂停'}
        </button>
        <span className={`conn ${connected ? 'ok' : 'bad'}`}>
          {connected ? '已连接' : '重连中'}
        </span>
      </div>
    </header>
  )
}
