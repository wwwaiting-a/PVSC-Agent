import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useTwin } from '../store'
import type { AgentConfig, AgentSession, AgentStep, AgentUsage } from '../types'

const STATUS_LABEL: Record<string, string> = {
  running: '执行中',
  paused: '已暂停',
  needs_approval: '等待授权',
  done: '已完成',
  failed: '失败',
  max_steps: '达到步数',
}

const TRIGGER_LABEL: Record<string, string> = {
  manual: '手动',
  anomaly: '异常触发',
  periodic: '定时',
}

const DEVICE_RE = /DC-0[1-6]|BESS-01|PV-01|TR-01/g

export default function AgentConsole() {
  const open = useTwin((x) => x.agentOpen)
  const setOpen = useTwin((x) => x.setAgentOpen)
  const [cfg, setCfg] = useState<AgentConfig | null>(null)
  const [sessions, setSessions] = useState<AgentSession[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<AgentSession | null>(null)
  const [prompt, setPrompt] = useState('请巡检当前运行状态，发现风险时给出处置建议。')
  const [busy, setBusy] = useState<string | null>(null)
  const [modeBusy, setModeBusy] = useState(false)
  const [usage, setUsage] = useState<AgentUsage | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refreshUsage = useCallback(async () => {
    try {
      setUsage(await api.agentUsage())
    } catch {
      /* 后端未就绪时静默 */
    }
  }, [])

  const refreshSessions = useCallback(async (preferNewest = false) => {
    try {
      const list = await api.agentSessions(20)
      setSessions(list)
      if (preferNewest) {
        setSelected(list[0]?.id ?? null)
      } else {
        setSelected((prev) => prev ?? list[0]?.id ?? null)
      }
    } catch {
      /* 后端未就绪时静默 */
    }
  }, [])

  useEffect(() => {
    if (!open) return
    api.agentConfig().then(setCfg).catch(() => {})
    refreshSessions()
    refreshUsage()
    const timer = window.setInterval(refreshSessions, 3000)
    const usageTimer = window.setInterval(refreshUsage, 5000)
    return () => {
      window.clearInterval(timer)
      window.clearInterval(usageTimer)
    }
  }, [open, refreshSessions, refreshUsage])

  useEffect(() => {
    if (!open || !selected) return
    let alive = true
    const load = () =>
      api
        .agentSession(selected)
        .then((s) => {
          if (alive) setDetail(s)
        })
        .catch(() => {})
    setDetail(null)
    load()
    const timer = window.setInterval(load, 3000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [open, selected])

  const runInspect = async () => {
    setBusy('run')
    setError(null)
    setNotice(null)
    try {
      const s = await api.agentRun({
        prompt,
        auto_approve: cfg?.auto_approve ?? true,
      })
      setSelected(s.id)
      setDetail(s)
      setNotice(`会话已提交：${STATUS_LABEL[s.status] ?? s.status}`)
      await refreshSessions()
      await refreshUsage()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const toggleMode = async () => {
    if (!cfg || modeBusy) return
    setModeBusy(true)
    setError(null)
    try {
      const next = await api.setAgentMode(!cfg.auto_approve)
      setCfg(next)
      setNotice(
        next.auto_approve
          ? '已切换为自动授权'
          : '已切换为人工审批：写/外部动作会停在审批卡',
      )
      await refreshSessions()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setModeBusy(false)
    }
  }

  const inject = async (kind: string) => {
    setBusy(kind)
    setError(null)
    setNotice(null)
    try {
      await api.injectAnomaly(kind, 600)
      setNotice('异常已注入，watcher 会在 2 秒内接管')
      setSelected(null)
      await refreshSessions(true)
      window.setTimeout(() => refreshSessions(true), 2500)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const approve = async (ok: boolean) => {
    if (!detail) return
    setBusy('approve')
    setError(null)
    try {
      const s = (await api.agentApprove(detail.id, ok)) as AgentSession & {
        ok?: boolean
        error?: string
      }
      if (!s.id) {
        setError(s.error ?? '授权失败：会话没有 pending 动作')
        return
      }
      setDetail(s)
      setNotice(ok ? '已批准，Agent 继续执行' : '已拒绝该动作')
      await refreshSessions()
      await refreshUsage()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  if (!open) return null

  const modelLabel = cfg
    ? cfg.model.startsWith('policy')
      ? 'policy:offline'
      : cfg.model.replace(/^deepseek:/, '')
    : '…'
  const steps = detail?.steps.filter((s) => s.phase !== 'trace') ?? []
  const trace = detail?.steps.find((s) => s.phase === 'trace')

  return (
    <>
      <div className="agent-backdrop" onClick={() => setOpen(false)} />
      <aside className="agent-drawer" aria-label="Agent 控制台">
        <header className="agent-head">
          <div>
            <div className="agent-title-row">
              <h2>Agent 控制台</h2>
              <span className={`agent-status s-${detail?.status ?? 'idle'}`}>
                {detail ? STATUS_LABEL[detail.status] ?? detail.status : '未选择'}
              </span>
            </div>
            <p>会话 · 工具 · 授权 · trace</p>
          </div>
          <button className="agent-close" onClick={() => setOpen(false)}>
            关闭
          </button>
        </header>

        <div className="agent-meta">
          <span>
            模型 <b>{modelLabel}</b>
          </span>
          <button
            className={`agent-mode ${cfg?.auto_approve ? 'auto' : 'manual'}`}
            onClick={toggleMode}
            disabled={modeBusy || !cfg}
            title="切换自动授权 / 人工审批"
          >
            {cfg?.auto_approve ? '自动授权' : '人工审批'}
          </button>
          <span className={cfg?.auto_engine === 'policy' ? 'on' : ''}>
            自动 {cfg?.auto_engine === 'policy' ? '策略' : 'LLM'}
          </span>
          <span className={cfg?.maintenance_webhook || cfg?.dingtalk_webhook ? 'on' : ''}>
            通知 {cfg?.maintenance_webhook || cfg?.dingtalk_webhook ? '已接' : '模拟'}
          </span>
          <span className={cfg?.jev?.available ? 'on' : ''}>
            Jev {cfg?.jev?.enabled ? (cfg?.jev?.available ? '可用' : '未配置') : '关闭'}
          </span>
        </div>

        <div className="agent-usage">
          <span className="agent-usage-label">Token 用量</span>
          <span>总 <b>{usage?.total_tokens ?? 0}</b></span>
          <span>今日 <b>{usage?.today_tokens ?? 0}</b></span>
          <span>本次 <b>{usage?.live_tokens ?? 0}</b></span>
          <span>自动 <b>{usage?.auto_tokens ?? 0}</b></span>
          <span>手动 <b>{usage?.manual_tokens ?? 0}</b></span>
          <span>会话 <b>{usage?.sessions ?? 0}</b></span>
        </div>

        <div className="agent-runbar">
          <input
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !busy) runInspect()
            }}
            placeholder="给 Agent 的巡检指令"
          />
          <button className="agent-btn primary" disabled={!!busy} onClick={runInspect}>
            {busy === 'run' ? '提交中…' : '巡检'}
          </button>
        </div>

        <div className="agent-scenarios">
          <span className="agent-scenarios-label">场景</span>
          <button disabled={!!busy} onClick={() => inject('bess.over_temp')}>
            储能过温
          </button>
          <button disabled={!!busy} onClick={() => inject('charger.fault')}>
            桩故障
          </button>
          <button disabled={!!busy} onClick={() => inject('grid.overload')}>
            关口越限
          </button>
        </div>

        {(notice || error) && (
          <div className={`agent-notice ${error ? 'bad' : ''}`}>{error ?? notice}</div>
        )}

        <div className="agent-body">
          <section className="agent-sessions">
            <div className="agent-section-title">
              会话 <span>{sessions.length}</span>
            </div>
            {sessions.length === 0 && <div className="agent-empty">还没有会话</div>}
            {sessions.map((s) => (
              <button
                key={s.id}
                className={`agent-session ${selected === s.id ? 'on' : ''}`}
                onClick={() => setSelected(s.id)}
              >
                <span className={`agent-dot s-${s.status}`} />
                <span className="agent-session-main">
                  <b>{TRIGGER_LABEL[s.trigger] ?? s.trigger}</b>
                  <em>{s.final ?? STATUS_LABEL[s.status] ?? s.status}</em>
                </span>
                <time>{s.created_at.slice(11, 19)}</time>
              </button>
            ))}
          </section>

          <section className="agent-detail">
            {!detail ? (
              <div className="agent-empty">选择左侧会话，或点"巡检"新建一个</div>
            ) : (
              <>
                <div className="agent-detail-head">
                  <div>
                    <b>{TRIGGER_LABEL[detail.trigger] ?? detail.trigger}</b>
                    <span> · {detail.model}</span>
                    {detail.usage?.total_tokens ? (
                      <span> · {detail.usage.total_tokens} tok</span>
                    ) : null}
                  </div>
                  <code>{detail.id}</code>
                </div>

                {detail.final && (
                  <div className="agent-final">
                    <RichText text={detail.final} />
                  </div>
                )}
                {detail.error && <div className="agent-error">{detail.error}</div>}

                {detail.pending && (
                  <div className="agent-approval">
                    <div className="agent-approval-head">
                      <b>待授权动作</b>
                      <span>{detail.pending.permission}</span>
                    </div>
                    <strong>{detail.pending.call.name}</strong>
                    <pre>{JSON.stringify(detail.pending.call.args, null, 2)}</pre>
                    <div className="agent-approval-actions">
                      <button
                        className="agent-btn primary"
                        disabled={!!busy}
                        onClick={() => approve(true)}
                      >
                        批准
                      </button>
                      <button
                        className="agent-btn danger"
                        disabled={!!busy}
                        onClick={() => approve(false)}
                      >
                        拒绝
                      </button>
                    </div>
                  </div>
                )}

                <div className="agent-section-title">
                  步骤 <span>{steps.length}</span>
                </div>
                <div className="agent-steps">
                  {steps.map((step) =>
                    step.phase === 'tool' ? (
                      <ToolStep key={step.n} step={step} />
                    ) : (
                      <ModelStep key={step.n} step={step} />
                    ),
                  )}
                </div>

                {trace && (
                  <details className="agent-trace">
                    <summary>Trace：{trace.path ?? '已落盘'}</summary>
                    <pre>{JSON.stringify(detail, null, 2)}</pre>
                  </details>
                )}
              </>
            )}
          </section>
        </div>
      </aside>
    </>
  )
}

function ModelStep({ step }: { step: AgentStep }) {
  return (
    <div className="agent-step model">
      <div className="agent-step-head">
        <span>模型</span>
        <em>{step.model ?? ''}</em>
        {step.meta?.decision && (
          <em className="agent-decision">
            {step.meta.decision === 'jev' ? 'Jev' : 'Policy'}
            {step.meta.strategy ? ` · ${step.meta.strategy}` : ''}
            {typeof step.meta.confidence === 'number'
              ? ` · ${step.meta.confidence.toFixed(2)}`
              : ''}
          </em>
        )}
        {step.ms !== undefined && <time>{Math.round(step.ms)} ms</time>}
      </div>
      <div className="agent-step-text">
        <RichText text={step.text || '…'} />
      </div>
      {step.tool_calls && step.tool_calls.length > 0 && (
        <div className="agent-calls">
          {step.tool_calls.map((c, i) => (
            <span key={`${c.name}-${i}`}>{c.name}</span>
          ))}
        </div>
      )}
    </div>
  )
}

function ToolStep({ step }: { step: AgentStep }) {
  const text = `${JSON.stringify(step.args ?? {})} ${step.result ?? ''}`
  return (
    <div className={`agent-step tool ${step.ok ? 'ok' : 'bad'}`}>
      <div className="agent-step-head">
        <span>工具 · {step.tool}</span>
        <em>{step.ok ? '成功' : step.code ?? '失败'}</em>
        {step.ms !== undefined && <time>{Math.round(step.ms)} ms</time>}
      </div>
      <DeviceChips text={text} />
      <details>
        <summary>参数</summary>
        <pre>{JSON.stringify(step.args ?? {}, null, 2)}</pre>
      </details>
      <details>
        <summary>结果</summary>
        <pre>{step.result ?? '（空）'}</pre>
      </details>
    </div>
  )
}

function DeviceChips({ text }: { text: string }) {
  const ids = Array.from(new Set(text.match(DEVICE_RE) ?? []))
  if (ids.length === 0) return null
  return (
    <div className="agent-devices">
      {ids.map((id) => (
        <button
          key={id}
          className="device-chip"
          title={`在 3D 场景中定位 ${id}`}
          onClick={() => focusDevice(id)}
        >
          {id}
        </button>
      ))}
    </div>
  )
}

function RichText({ text }: { text: string }) {
  const lines = text.split(/\r?\n/)
  return (
    <div className="agent-rich">
      {lines.map((line, i) => {
        const trimmed = line.trim()
        if (!trimmed) return <div key={i} className="agent-rich-gap" />
        const heading = trimmed.match(/^#{1,6}\s+(.*)$/)
        if (heading) return <h4 key={i}>{inline(heading[1])}</h4>
        const item = trimmed.match(/^[-*]\s+(.*)$/)
        if (item) {
          return (
            <div key={i} className="agent-rich-li">
              <span>•</span>
              <div>{inline(item[1])}</div>
            </div>
          )
        }
        return <p key={i}>{inline(trimmed)}</p>
      })}
    </div>
  )
}

function inline(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={i}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={i}>{part.slice(1, -1)}</code>
    }
    return <span key={i}>{part}</span>
  })
}

function focusDevice(id: string) {
  window.dispatchEvent(new CustomEvent('twin:focus', { detail: id }))
}
