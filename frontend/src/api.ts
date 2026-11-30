import type {
  AgentConfig,
  AgentSession,
  AgentUsage,
  HistoryResponse,
} from './types'

const BASE = '/api'

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`)
  if (!res.ok) throw new Error(`${path} -> ${res.status}`)
  return res.json() as Promise<T>
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = (await res.json().catch(() => ({}))) as T & { detail?: string }
  if (!res.ok) throw new Error(data?.detail || `${path} -> ${res.status}`)
  return data
}

export const api = {
  state: () => get<unknown>('/state'),
  series: (metrics: string[], limit = 600) =>
    get<Record<string, [string, number][]>>(
      `/series?metrics=${encodeURIComponent(metrics.join(','))}&limit=${limit}`,
    ),
  events: (since = 0, limit = 200) => get<unknown[]>(`/events?since=${since}&limit=${limit}`),
  sessions: (limit = 50, active = false) =>
    get<unknown[]>(`/sessions?limit=${limit}&active=${active}`),
  catalog: () => get<unknown>('/catalog'),

  async setSpeed(speed: number) {
    await fetch(`${BASE}/control/speed`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ speed }),
    })
  },
  async setPaused(paused: boolean) {
    await fetch(`${BASE}/control/pause`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paused }),
    })
  },
  async setDispatch(mode: 'rule' | 'plan') {
    await fetch(`${BASE}/control/dispatch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
  },

  // ---- Agent Harness -----------------------------------------------------
  agentConfig: () => get<AgentConfig>('/agent/config'),
  agentSessions: (limit = 20) => get<AgentSession[]>(`/agent/sessions?limit=${limit}`),
  agentSession: (id: string) =>
    get<AgentSession>(`/agent/sessions/${encodeURIComponent(id)}`),
  agentRun: (body: {
    prompt?: string
    trigger?: string
    anomaly_id?: string
    auto_approve?: boolean
  }) => post<AgentSession>('/agent/run', body),
  agentApprove: (sessionId: string, approve: boolean, approvedBy = 'operator') =>
    post<AgentSession>('/agent/approve', {
      session_id: sessionId,
      approve,
      approved_by: approvedBy,
    }),
  setAgentMode: (autoApprove: boolean) =>
    post<AgentConfig>('/agent/mode', { auto_approve: autoApprove }),
  agentUsage: () => get<AgentUsage>('/agent/usage'),
  historySessions: (params: {
    limit?: number
    trigger?: string
    status?: string
    q?: string
  } = {}) => {
    const qs = new URLSearchParams()
    qs.set('limit', String(params.limit ?? 100))
    if (params.trigger) qs.set('trigger', params.trigger)
    if (params.status) qs.set('status', params.status)
    if (params.q) qs.set('q', params.q)
    return get<HistoryResponse>(`/history/sessions?${qs.toString()}`)
  },
  historySession: (id: string) =>
    get<AgentSession>(`/history/sessions/${encodeURIComponent(id)}`),
  injectAnomaly: (kind: string, duration_s = 600) =>
    post<unknown>('/scenario/anomaly', { kind, duration_s }),
  insertVehicle: () => post<unknown>('/kernel/queue/insert', {}),
}
