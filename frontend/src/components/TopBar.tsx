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
  const setHistoryOpen = useTwin((x) => x.setHistoryOpen)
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
    if (ended) return
    setSpeed(v)
    await api.setSpeed(v)
  }
  const toggle = async () => {
    if (ended) return
    setPaused((p) => !p)
    await api.setPaused(!paused)
  }

  const period = s?.tariff.period ?? 'flat'
  const price = s?.tariff.price ?? 0
  const horizon = s?.horizon
  const ended = Boolean(s?.clock.ended || horizon?.ended)
  const day = Math.min(
    horizon?.days ?? 7,
    Math.floor(horizon?.elapsed_days ?? 0) + 1,
  )
  const detected = s?.detections?.length ?? 0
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
        {horizon && (
          <span
            className={`horizon ${ended ? 'ended' : ''}`}
            title={`仿真窗口 ${horizon.start} → ${horizon.end}`}
          >
            {ended ? `${horizon.days} 日仿真已结束` : `第 ${day} / ${horizon.days} 天`}
          </span>
        )}
        <span
          className={`detector-badge ${detected ? 'alert' : ''}`}
          title="DetectionService 持续读取遥测快照；连续异常才触发 Agent"
        >
          检测器 {detected ? `${detected} 异常` : '运行中'}
        </span>
      </div>

      <div className="toolbar">
        <div className="speeds">
          {SPEEDS.map((v) => (
            <button
              key={v}
              className={speed === v ? 'on' : ''}
              onClick={() => pick(v)}
              disabled={ended}
            >
              {v}×
            </button>
          ))}
        </div>

        <button
          className="history-toggle"
          onClick={() => setHistoryOpen(true)}
          title="从 SQLite 读取运行历史"
        >
          历史
        </button>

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

        <a
          className="report-link"
          href="/api/report/daily.pdf"
          download
          title="下载当天仿真日报 PDF"
        >
          日报 PDF
        </a>

        <button className={`pause ${paused ? 'on' : ''}`} onClick={toggle} disabled={ended}>
          {ended ? '已结束' : paused ? '继续' : '暂停'}
        </button>
        <span className={`conn ${connected ? 'ok' : 'bad'}`}>
          {connected ? '已连接' : '重连中'}
        </span>
      </div>
    </header>
  )
}
