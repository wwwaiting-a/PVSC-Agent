import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useTwin } from '../store'
import type { AgentSession, HistorySession } from '../types'

const STATUS_LABEL: Record<string, string> = {
  running: '执行中',
  paused: '已暂停',
  needs_approval: '等待授权',
  done: '已完成',
  failed: '失败',
  max_steps: '达到步数',
}

const TRIGGER_LABEL: Record<string, string> = {
  manual: '手动巡检',
  anomaly: '异常触发',
  periodic: '定时',
}

export default function HistoryPanel() {
  const open = useTwin((x) => x.historyOpen)
  const setOpen = useTwin((x) => x.setHistoryOpen)
  const [rows, setRows] = useState<HistorySession[]>([])
  const [total, setTotal] = useState(0)
  const [query, setQuery] = useState('')
  const [trigger, setTrigger] = useState('')
  const [status, setStatus] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<AgentSession | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setBusy(true)
    setError(null)
    try {
      const data = await api.historySessions({
        limit: 100, trigger, status, q: query,
      })
      setRows(data.sessions)
      setTotal(data.total)
      setSelected((prev) => prev ?? data.sessions[0]?.id ?? null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }, [query, trigger, status])

  useEffect(() => {
    if (open) load()
  }, [open, load])

  useEffect(() => {
    if (!open || !selected) return
    let alive = true
    api.historySession(selected)
      .then((s) => alive && setDetail(s))
      .catch(() => alive && setDetail(null))
    return () => { alive = false }
  }, [open, selected])

  if (!open) return null

  const steps = detail?.steps.filter((s) => s.phase !== 'trace') ?? []
  const trace = detail?.steps.find((s) => s.phase === 'trace')
  const jevUsed = steps.some((s) => s.meta?.decision === 'jev')

  return (
    <>
      <div className="history-backdrop" onClick={() => setOpen(false)} />
      <section className="history-panel" aria-label="运行历史">
        <header className="history-head">
          <div>
            <h2>运行历史</h2>
            <p>SQLite · agent_sessions · {total} 条会话</p>
          </div>
          <div className="history-actions">
            <button onClick={load} disabled={busy}>{busy ? '刷新中' : '刷新'}</button>
            <button onClick={() => setOpen(false)}>关闭</button>
          </div>
        </header>

        <div className="history-filters">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索 ID / final / prompt"
          />
          <select value={trigger} onChange={(e) => setTrigger(e.target.value)}>
            <option value="">全部触发</option>
            <option value="manual">手动巡检</option>
            <option value="anomaly">异常触发</option>
          </select>
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">全部状态</option>
            <option value="done">已完成</option>
            <option value="paused">已暂停</option>
            <option value="needs_approval">等待授权</option>
            <option value="failed">失败</option>
            <option value="max_steps">达到步数</option>
          </select>
        </div>

        {error && <div className="history-error">{error}</div>}

        <div className="history-body">
          <div className="history-list">
            {rows.length === 0 && <div className="history-empty">暂无历史会话</div>}
            {rows.map((r) => (
              <button
                key={r.id}
                className={`history-row ${selected === r.id ? 'on' : ''}`}
                onClick={() => setSelected(r.id)}
              >
                <span className={`history-dot s-${r.status}`} />
                <span className="history-row-main">
                  <b>{TRIGGER_LABEL[r.trigger] ?? r.trigger}</b>
                  <em>{r.final ?? STATUS_LABEL[r.status] ?? r.status}</em>
                  <small>
                    {r.t_virtual?.slice(0, 16).replace('T', ' ') ?? r.created_at.slice(0, 16).replace('T', ' ')}
                    {' · '}{r.model}
                    {' · '}{r.total_tokens} tok
                  </small>
                </span>
                <span className="history-row-meta">
                  <i className={`s-${r.status}`}>{STATUS_LABEL[r.status] ?? r.status}</i>
                  <small>{r.steps} 步</small>
                </span>
              </button>
            ))}
          </div>

          <div className="history-detail">
            {!detail ? (
              <div className="history-empty">选择左侧会话查看详情</div>
            ) : (
              <>
                <div className="history-detail-head">
                  <div>
                    <b>{TRIGGER_LABEL[detail.trigger] ?? detail.trigger}</b>
                    <span> · {detail.model}</span>
                    {jevUsed && <span className="history-decision-head"> · Jev</span>}
                    <span> · {detail.usage?.total_tokens ?? 0} tok</span>
                  </div>
                  <code>{detail.id}</code>
                </div>
                <div className="history-meta">
                  <span>状态 {STATUS_LABEL[detail.status] ?? detail.status}</span>
                  <span>虚拟时间 {detail.t_virtual ?? '—'}</span>
                  <span>创建 {detail.created_at}</span>
                  {detail.anomaly_id && <span>异常 {detail.anomaly_id}</span>}
                </div>
                {detail.final && <div className="history-final">{detail.final}</div>}
                {detail.error && <div className="history-error">{detail.error}</div>}
                <div className="history-step-title">步骤 {steps.length}</div>
                <div className="history-steps">
                  {steps.map((s) => (
                    <div key={s.n} className={`history-step ${s.phase}`}>
                      <span>{s.phase === 'tool' ? '工具' : '模型'}</span>
                      <b>
                        {s.tool ?? s.model ?? ''}
                        {s.meta?.decision && (
                          <i className="history-decision">
                            {s.meta.decision === 'jev' ? 'Jev' : 'Policy'}
                            {s.meta.strategy ? ` · ${s.meta.strategy}` : ''}
                            {typeof s.meta.confidence === 'number'
                              ? ` · ${s.meta.confidence.toFixed(2)}`
                              : ''}
                          </i>
                        )}
                      </b>
                      <em>{s.ms !== undefined ? `${Math.round(s.ms)} ms` : ''}</em>
                      <p>
                        {s.phase === 'tool'
                          ? `${s.ok ? '成功' : s.code ?? '失败'}${s.args ? ` · ${JSON.stringify(s.args)}` : ''}`
                          : (s.text || '…')}
                      </p>
                    </div>
                  ))}
                </div>
                {trace && (
                  <details className="history-trace">
                    <summary>trace：{trace.path ?? '已落盘'}</summary>
                    <pre>{JSON.stringify(detail, null, 2)}</pre>
                  </details>
                )}
              </>
            )}
          </div>
        </div>
      </section>
    </>
  )
}
