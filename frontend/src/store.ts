import { create } from 'zustand'
import type { TwinEvent, TwinState } from './types'

export interface Point {
  t: string
  pv: number
  ev: number
  bess: number
  grid: number
}

const MAX_POINTS = 240

interface TwinStore {
  state: TwinState | null
  events: TwinEvent[]
  history: Point[]
  connected: boolean
  agentOpen: boolean
  historyOpen: boolean
  setState: (s: TwinState) => void
  pushEvent: (e: TwinEvent) => void
  seedHistory: (h: Point[]) => void
  setConnected: (v: boolean) => void
  setAgentOpen: (v: boolean) => void
  setHistoryOpen: (v: boolean) => void
}

export const useTwin = create<TwinStore>((set) => ({
  state: null,
  events: [],
  history: [],
  connected: false,
  agentOpen: false,
  historyOpen: false,

  setState: (s) =>
    set((prev) => {
      const last = prev.history[prev.history.length - 1]
      const history =
        last && last.t === s.t_virtual
          ? prev.history
          : [
              ...prev.history,
              { t: s.t_virtual, pv: s.pv.p, ev: s.ev.p, bess: s.bess.p, grid: s.station.p_grid },
            ].slice(-MAX_POINTS)
      return { state: s, history }
    }),

  pushEvent: (e) =>
    set((prev) => {
      // 按 seq 去重：断线重连补发时不会出现重复行
      if (prev.events.some((x) => x.seq === e.seq)) return prev
      return { events: [e, ...prev.events].slice(0, 80) }
    }),

  seedHistory: (h) => set({ history: h.slice(-MAX_POINTS) }),
  setConnected: (v) => set({ connected: v }),
  setAgentOpen: (v) => set({ agentOpen: v }),
  setHistoryOpen: (v) => set({ historyOpen: v }),
}))

/** 单例 SSE 连接：断线由浏览器自动重连（带 Last-Event-ID 续传）。 */
let source: EventSource | null = null

export function startStream(): void {
  if (source) return
  source = new EventSource('/api/stream')
  const { setState, pushEvent, setConnected } = useTwin.getState()

  source.onopen = () => setConnected(true)
  source.onerror = () => setConnected(false)
  source.addEventListener('state', (ev) => {
    try {
      setState(JSON.parse((ev as MessageEvent).data) as TwinState)
      setConnected(true)
    } catch {
      /* ignore malformed frame */
    }
  })
  source.addEventListener('event', (ev) => {
    try {
      pushEvent(JSON.parse((ev as MessageEvent).data) as TwinEvent)
    } catch {
      /* ignore */
    }
  })
}
