import { useState } from 'react'
import { api } from '../api'
import { describe } from '../eventText'
import { fmtClock } from '../format'
import { useTwin } from '../store'

export default function SideRail() {
  const events = useTwin((x) => x.events)
  const alarms = useTwin((x) => x.state?.alarms) ?? []
  const active = alarms.filter((a) => !a.cleared).slice(0, 3)
  // 事件流里 state.snapshot 这类"内部帧"不给人看，计数也按可见条目算
  const items = events.flatMap((e) => {
    const line = describe(e)
    return line ? [{ e, line }] : []
  })

  return (
    <aside className="rail right">
      <div className="panel feed-panel">
        <div className="panel-head">
          <h2>事件</h2>
          <span>{items.length} 条</span>
        </div>
        <div className="feed">
          {items.length === 0 && <div className="feed-empty">等待事件</div>}
          {items.map(({ e, line }) => (
            <div key={e.seq} className={`feed-item tone-${line.tone}`}>
              <div>
                <div className="feed-title">{line.title}</div>
                {line.detail && <div className="feed-detail">{line.detail}</div>}
              </div>
              <time>{fmtClock(e.t_virtual)}</time>
            </div>
          ))}
        </div>
      </div>

      <QueuePanel />

      <div className="panel alarm-panel">
        <div className="panel-head">
          <h2>告警</h2>
          <span>{active.length ? `${active.length} 条未恢复` : '无'}</span>
        </div>
        <div className="alarms">
          {active.length === 0 ? (
            <div className="alarm-empty">运行正常</div>
          ) : (
            active.map((a) => (
              <div key={a.id} className={`alarm-row ${a.level}`}>
                <strong>{a.level === 'critical' ? '严重' : '预警'}</strong>
                <span>{a.message}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </aside>
  )
}

function QueuePanel() {
  const queue = useTwin((x) => x.state?.ev.queue_list) ?? []
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const insert = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.insertVehicle()
      setOpen(true)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="panel queue-panel">
      <div className="panel-head">
        <h2>排队</h2>
        <span>{queue.length} 辆</span>
        <button className="queue-insert" onClick={insert} disabled={busy}>
          {busy ? '插单中' : '插单'}
        </button>
        <button className="queue-toggle" onClick={() => setOpen((o) => !o)}>
          {open ? '收起' : '展开'}
        </button>
      </div>

      {error && <div className="queue-error">{error}</div>}

      {open &&
        (queue.length === 0 ? (
          <div className="queue-empty">当前无车排队</div>
        ) : (
          <table className="queue-table">
            <thead>
              <tr>
                <th>次序</th>
                <th>车牌</th>
                <th>到达</th>
                <th>等待</th>
              </tr>
            </thead>
            <tbody>
              {queue.map((q, i) => (
                <tr key={q.plate}>
                  <td>{i + 1}</td>
                  <td className="plate">
                    {q.priority && <span className="queue-priority">插</span>}
                    {q.plate}
                  </td>
                  <td>{fmtClock(q.arrived_at).slice(0, 5)}</td>
                  <td>{Math.max(1, Math.round(q.waited_s / 60))} 分</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
    </div>
  )
}
