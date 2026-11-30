import { useEffect, useState } from 'react'
import { api } from '../api'
import { fmtClock, fmtDate } from '../format'
import { useTwin } from '../store'
import type { AgentConfig } from '../types'

const SPEEDS = [1, 10, 60, 300]

export default function TopBar() {
  const s = useTwin((x) => x.state)
  const connected = useTwin((x) => x.connected)
  const agentOpen = useTwin((x) => x.agentOpen)
  const setAgentOpen = useTwin((x) => x.setAgentOpen)
  const [speed, setSpeed] = useState(60)
  const [paused, setPaused] = useState(false)
  const [agentCfg, setAgentCfg] = useState<AgentConfig | null>(null)

  useEffect(() => {
    if (!s) return
    setSpeed(s.clock.speed)
    setPaused(s.clock.paused)
  }, [s?.clock.speed, s?.clock.paused])

  useEffect(() => {
    let alive = true
    const load = () =>
      api
        .agentConfig()
        .then((cfg) => alive && setAgentCfg(cfg))
        .catch(() => {})
    load()
    const timer = window.setInterval(load, 15000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [])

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
  const modelLabel = agentCfg
    ? agentCfg.model.startsWith('policy')
      ? 'policy'
      : agentCfg.model.replace(/^deepseek:/, '')
    : '…'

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
        <div className="speeds">
          {SPEEDS.map((v) => (
            <button key={v} className={speed === v ? 'on' : ''} onClick={() => pick(v)}>
              {v}×
            </button>
          ))}
        </div>

        <button
          className={`agent-toggle ${agentOpen ? 'on' : ''}`}
          onClick={() => setAgentOpen(!agentOpen)}
          title="打开 Agent 控制台：会话、工具、审批、trace"
        >
          <span className="agent-toggle-label">Agent</span>
          <span className="agent-toggle-model">{modelLabel}</span>
          <span className={`agent-toggle-auto ${agentCfg?.auto_approve ? 'auto' : 'manual'}`}>
            {agentCfg?.auto_approve ? 'AUTO' : 'MANUAL'}
          </span>
        </button>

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
