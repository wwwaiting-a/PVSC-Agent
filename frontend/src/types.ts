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
}

export interface TwinState {
  t_virtual: string
  mode: string
  dispatch: { mode: 'rule' | 'plan'; plan_points: number }
  clock: { speed: number; paused: boolean }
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
