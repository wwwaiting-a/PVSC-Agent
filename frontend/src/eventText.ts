import type { TwinEvent } from './types'

export interface EventLine {
  tone: 'ok' | 'warn' | 'bad' | 'info'
  title: string
  detail?: string
}

const ANOMALY_LABEL: Record<string, string> = {
  'charger.fault': '充电桩故障',
  'bess.over_temp': '储能过温',
  'pv.cloud_drop': '光伏出力下降',
  'grid.overload': '需量越限',
}

const BESS_LABEL: Record<string, string> = {
  standby: '待机',
  charging: '充电',
  discharging: '放电',
  derated: '降额',
}

/** 把领域事件翻译成一句人话——事件流是给人看的，不是日志转储。 */
export function describe(e: TwinEvent): EventLine | null {
  const p = e.payload as Record<string, any>
  const charger = p.charger ?? e.subject ?? ''
  switch (e.type) {
    case 'session.requested':
      return {
        tone: 'info',
        title: `${p.plate} 到达，进入队列`,
        detail: `${p.model} · ${p.capacity_kwh} kWh · 队列 ${p.queue_len} 辆`,
      }
    case 'session.rejected':
      return {
        tone: 'warn',
        title: `${p.plate} 未能入场`,
        detail: `排队已满（${p.queue_capacity} 辆）· ${p.reason}`,
      }
    case 'session.started':
      return {
        tone: 'info',
        title: `${p.plate} 驶入 ${charger}`,
        detail: `${p.model} · SOC ${(p.soc_start * 100).toFixed(0)}% → ${(p.soc_target * 100).toFixed(0)}% · 等待 ${Math.round((p.wait_s ?? 0) / 60)} 分钟`,
      }
    case 'session.plugged':
      return {
        tone: 'ok',
        title: `${p.plate} 已插枪，开始充电`,
        detail: `${charger} · 起充 SOC ${(p.soc_start * 100).toFixed(0)}%`,
      }
    case 'session.completed':
      return {
        tone: 'ok',
        title: `${p.plate} 充电完成`,
        detail: `+${p.energy_kwh} kWh · ${p.cost_yuan} 元 · SOC ${(p.soc_end * 100).toFixed(0)}%`,
      }
    case 'session.ended':
      return {
        tone: 'info',
        title: `${p.plate} 驶离 ${charger}`,
        detail: `${p.energy_kwh} kWh · 停留 ${Math.round((p.duration_s ?? 0) / 60)} 分钟`,
      }
    case 'session.aborted':
      return {
        tone: 'bad',
        title: `${p.plate} 充电中止`,
        detail: `${charger} · ${p.reason} · 已充 ${p.energy_kwh} kWh`,
      }
    case 'bess.state_changed':
      return {
        tone: 'info',
        title: `储能${BESS_LABEL[p.state] ?? p.state}`,
        detail: p.soc !== undefined ? `SOC ${(p.soc * 100).toFixed(1)}%` : p.reason,
      }
    case 'charger.state_changed':
      return {
        tone: p.state === 'fault' ? 'bad' : 'ok',
        title: `${e.subject} ${p.state === 'fault' ? '故障停用' : '恢复可用'}`,
        detail: p.reason,
      }
    case 'anomaly.detected':
      return {
        tone: p.severity === 'critical' ? 'bad' : p.severity === 'warning' ? 'warn' : 'info',
        title: `检测到 ${ANOMALY_LABEL[p.kind] ?? p.kind} · ${p.subject ?? e.subject}`,
        detail: `${p.detail ?? ''} · 置信度 ${Math.round((p.confidence ?? 0) * 100)}%`,
      }
    case 'anomaly.raised':
      return {
        tone: p.severity === 'critical' ? 'bad' : p.severity === 'warning' ? 'warn' : 'info',
        title: `故障注入（测试）· ${ANOMALY_LABEL[p.kind] ?? p.kind}`,
        detail: `${p.subject ?? e.subject} · ${p.detail}`,
      }
    case 'anomaly.cleared':
      return {
        tone: 'ok',
        title: `${ANOMALY_LABEL[p.kind] ?? p.kind} 已恢复`,
        detail: `${p.subject ?? e.subject} · 持续 ${Math.round((p.duration_s ?? 0) / 60)} 分钟`,
      }
    case 'station.derated':
      return {
        tone: 'warn',
        title: '需量控制触发',
        detail: `充电功率降至 ${(p.factor * 100).toFixed(0)}%`,
      }
    case 'bess.override_cleared':
      return {
        tone: 'info',
        title: '储能短期覆盖已到期',
        detail: `目标 ${p.kw} kW 已恢复自动调度`,
      }
    case 'command.requested':
      return {
        tone: 'info',
        title: `命令已提交：${p.action}`,
        detail: `${p.actor ?? ''} · ${p.reason || '无说明'}`,
      }
    case 'command.verified':
      return {
        tone: 'ok',
        title: `命令已生效：${p.action}`,
        detail: `回读 ${JSON.stringify(p.observed ?? {})}`,
      }
    case 'command.rejected':
      return {
        tone: 'bad',
        title: `命令被拒绝：${p.action}`,
        detail: `${p.code} · ${p.message ?? ''}`,
      }
    case 'command.compensated':
      return {
        tone: 'warn',
        title: `命令已回滚：${p.action ?? ''}`,
        detail: '回读不一致，已恢复到下发前状态',
      }
    case 'agent.session.started':
      return {
        tone: 'info',
        title: `Agent 会话开始 · ${p.trigger}`,
        detail: `${p.model} · ${p.actor}`,
      }
    case 'agent.tool_call':
      return {
        tone: p.ok === false ? 'warn' : 'ok',
        title: `Agent 调用 ${p.tool}`,
        detail: `${p.ok ? '成功' : p.code ?? '失败'} · ${Math.round(p.ms ?? 0)} ms`,
      }
    case 'agent.proposal':
      return {
        tone: 'warn',
        title: `Agent 提案待授权：${p.tool}`,
        detail: `权限 ${p.permission} · ${JSON.stringify(p.args ?? {})}`,
      }
    case 'agent.approved':
      return {
        tone: 'ok',
        title: `已授权 ${p.tool}`,
        detail: `授权人 ${p.approved_by}`,
      }
    case 'agent.rejected':
      return {
        tone: 'warn',
        title: `已拒绝 ${p.tool}`,
        detail: `操作人 ${p.approved_by}`,
      }
    case 'agent.paused':
      return {
        tone: 'info',
        title: 'Agent 会话已暂停',
        detail: '仿真暂停；会话停在安全点，不再调用工具',
      }
    case 'agent.resumed':
      return {
        tone: 'info',
        title: 'Agent 会话已恢复',
        detail: '仿真继续，会话从暂停点恢复',
      }
    case 'agent.final':
      return {
        tone: 'ok',
        title: 'Agent 处置完成',
        detail: p.final,
      }
    case 'agent.error':
      return {
        tone: 'bad',
        title: 'Agent 执行异常',
        detail: p.error,
      }
    case 'notification.sent': {
      const isDing = p.channel === 'dingtalk'
      const title = isDing
        ? '已发送钉钉告警'
        : `已发送维修工单 ${p.ticket_id ?? ''}`
      const provider = p.provider ? `${p.provider} · ` : ''
      return {
        tone: p.status === 'failed' ? 'bad' : 'ok',
        title,
        detail: `${provider}${p.status}${p.simulated ? ' · 模拟通道' : ' · 真实通道'}${p.error ? ` · ${p.error}` : ''}`,
      }
    }
    case 'kernel.horizon_reached':
      return {
        tone: 'info',
        title: `${p.days ?? 7} 日仿真结束`,
        detail: `${p.start ?? ''} → ${p.end ?? ''}，时钟已停止`,
      }
    case 'clock.speed':
      return { tone: 'info', title: `仿真倍速 ${p.speed}×` }
    case 'clock.paused':
      return { tone: 'info', title: p.paused ? '仿真暂停' : '仿真继续' }
    case 'kernel.error':
      return {
        tone: 'bad',
        title: '内核单步失败',
        detail: `${p.error} · ${p.message}`,
      }
    default:
      return null
  }
}
