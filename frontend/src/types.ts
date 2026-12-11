export type ChargerPhase = 'idle' | 'arriving' | 'charging' | 'done' | 'fault'
export type Period = 'valley' | 'flat' | 'peak'

export interface ChargerSession {
  id: string
  plate: string
  model: string
  model_code: string
  color: string
  status: 'arriving' | 'charging' | 'done' | 'closed'
  capacity_kwh: number
  soc: number
  soc_target: number
  energy_kwh: number
  cost_yuan: number
  progress: number
}

export interface ChargerState {
  id: string
  name: string
  state: ChargerPhase
  p: number
  rated_kw: number
  session: ChargerSession | null
}

export interface Alarm {
  id: number
  t_virtual: string
  level: 'critical' | 'warning' | 'info'
  code: string
  message: string
  cleared: number
}

export interface QueueCar {
  plate: string
  model: string
  model_code: string
  color: string
  arrived_at: string
  waited_s: number
  priority?: boolean
}

export interface TwinState {
  t_virtual: string
  mode: string
  dispatch: { mode: 'rule' | 'plan'; plan_points: number }
  clock: { speed: number; paused: boolean; ended?: boolean }
  horizon?: {
    days: number
    start: string
    end: string
    elapsed_days: number
    remaining_s: number
    ended: boolean
  }
  detections?: {
    id: string
    kind: string
    subject: string
    severity: string
    detail: string
    confidence: number
    t_detected: string
    source?: string
  }[]
  detector?: {
    active: number
    interval_s: number | null
  }
  tariff: { period: Period; price: number; label: string }
  pv: { p: number; irradiance: number; t_module: number; kwp: number }
  bess: { soc: number; p: number; state: string; t_cell: number; cycles: number }
  ev: { p: number; active: number; queue: number; queue_list: QueueCar[] }
  station: {
    p_grid: number
    p_aux: number
    load_rate: number
    transformer_kw: number
    cost_today: number
    energy_today: number
    pv_energy_today: number
    ev_energy_today: number
    import_energy_today: number
    export_energy_today: number
    peak_demand: number
    derate: number
  }
  chargers: ChargerState[]
  alarms: Alarm[]
}

export interface TwinEvent {
  seq: number
  t_virtual: string
  type: string
  subject: string
  payload: Record<string, unknown>
  mode: string
}

export interface VehicleModel {
  code: string
  name: string
  brand: string
  capacity_kwh: number
  max_charge_kw: number
  weight: number
  color: string
}

// ---------------------------------------------------------------------------
// Agent Harness
// ---------------------------------------------------------------------------
export interface AgentConfig {
  model: string
  model_available: boolean
  auto_approve: boolean
  auto_run: boolean
  auto_engine: string
  max_steps: number
  tools: string[]
  maintenance_webhook: boolean
  dingtalk_webhook?: boolean
  jev?: {
    enabled: boolean
    available: boolean
    model: string
    base_url?: string
    timeout_s?: number
    min_confidence?: number
  }
}

export interface AgentUsage {
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
  sessions: number
  today: string
  today_tokens: number
  today_sessions: number
  live_tokens: number
  live_sessions: number
  auto_tokens: number
  manual_tokens: number
  by_trigger: Record<string, { sessions: number; tokens: number }>
  by_model: Record<string, { sessions: number; tokens: number }>
  recent: {
    id: string
    created_at: string
    trigger: string
    model: string
    status: string
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  }[]
}

export interface AgentToolCall {
  name: string
  args: Record<string, unknown>
}

export interface AgentPending {
  call: {
    id: string
    name: string
    args: Record<string, unknown>
  }
  permission: string
}

export interface AgentStep {
  n: number
  phase: 'model' | 'tool' | 'trace' | string
  model?: string
  text?: string
  tool_calls?: AgentToolCall[]
  tool?: string
  args?: Record<string, unknown>
  ok?: boolean
  code?: string | null
  ms?: number
  result?: string
  path?: string
  usage?: Record<string, number>
  meta?: {
    decision?: string
    strategy?: string
    confidence?: number
    severity?: number | null
    needs_human?: boolean
    latency_ms?: number
    model?: string
    reason?: string
    [key: string]: unknown
  }
}

export interface AgentSession {
  id: string
  trigger: string
  actor: string
  created_at: string
  t_virtual?: string | null
  status: 'running' | 'paused' | 'needs_approval' | 'done' | 'failed' | 'max_steps' | string
  model: string
  anomaly_id?: string | null
  prompt?: string | null
  steps: AgentStep[]
  pending?: AgentPending | null
  final?: string | null
  usage?: Record<string, number>
  error?: string | null
}

export interface HistorySession {
  id: string
  created_at: string
  t_virtual?: string | null
  trigger: string
  actor?: string | null
  model: string
  status: string
  anomaly_id?: string | null
  final?: string | null
  total_tokens: number
  steps: number
}

export interface HistoryResponse {
  count: number
  total: number
  sessions: HistorySession[]
}
