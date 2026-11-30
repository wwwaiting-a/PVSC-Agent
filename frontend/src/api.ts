const BASE = '/api'

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`)
  if (!res.ok) throw new Error(`${path} -> ${res.status}`)
  return res.json() as Promise<T>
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
}
