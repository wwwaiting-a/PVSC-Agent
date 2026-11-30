import type { TwinEvent } from './types'

export interface EventLine {
  tone: 'ok' | 'warn' | 'bad' | 'info'
  title: string
  detail?: string
}

/** 把领域事件翻译成一句人话——事件流是给人看的，不是日志转储。 */
export function describe(e: TwinEvent): EventLine | null {
  const p = e.payload as Record<string, any>
  switch (e.type) {
    case 'session.started':
      return {
        tone: 'info',
        title: `${p.plate} 驶入 ${p.charger}`,
        detail: `${p.model} · ${p.capacity_kwh} kWh · SOC ${(p.soc_start * 100).toFixed(0)}% → ${(p.soc_target * 100).toFixed(0)}%`,
      }
    case 'session.plugged':
      return {
        tone: 'ok',
        title: `${p.plate} 已插枪，开始充电`,
        detail: `${p.charger} · 起充 SOC ${(p.soc_start * 100).toFixed(0)}%`,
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
        title: `${p.plate} 驶离 ${p.charger}`,
        detail: `${p.energy_kwh} kWh · 停留 ${Math.round((p.duration_s ?? 0) / 60)} 分钟`,
      }
    case 'bess.mode':
      return {
        tone: 'info',
        title:
          p.state === 'charging' ? '储能转入充电' : p.state === 'discharging' ? '储能转入放电' : '储能回到待机',
        detail: `SOC ${(p.soc * 100).toFixed(1)}%`,
      }
    case 'alarm.raised':
      return { tone: p.level === 'critical' ? 'bad' : 'warn', title: p.message }
    case 'alarm.cleared':
      return { tone: 'ok', title: `告警解除 ${p.code}` }
    case 'station.derated':
      return {
        tone: 'warn',
        title: '需量控制触发',
        detail: `充电功率降至 ${(p.factor * 100).toFixed(0)}%`,
      }
    case 'clock.speed':
      return { tone: 'info', title: `仿真倍速 ${p.speed}×` }
    case 'clock.paused':
      return { tone: 'info', title: p.paused ? '仿真暂停' : '仿真继续' }
    case 'dispatch.mode':
      return {
        tone: 'info',
        title: p.mode === 'plan' ? '储能切到日前 LP 计划' : '储能切到规则调度',
      }
    default:
      return null
  }
}
