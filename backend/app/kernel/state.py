"""内核状态对象。

只放"世界是什么"，不放"世界怎么演进"；演进逻辑在 simulator.py。
所有对象都能安全地转成 JSON（时间统一用 ISO 字符串）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..config import STATION


@dataclass(slots=True)
class Vehicle:
    id: str
    plate: str
    model_code: str
    model_name: str
    color: str
    capacity_kwh: float
    max_kw: float
    soc_start: float
    soc_target: float
    t_request: datetime
    priority: bool = False


@dataclass(slots=True)
class Session:
    id: str
    vehicle: Vehicle
    charger_id: str
    t_start: datetime
    t_plug: datetime
    status: str = "arriving"          # arriving | charging | done | aborted
    soc: float = 0.0
    energy_kwh: float = 0.0
    cost_yuan: float = 0.0
    p_kw: float = 0.0
    t_done: datetime | None = None
    eta_s: float | None = None

    @property
    def progress(self) -> float:
        span = max(1e-6, self.vehicle.soc_target - self.vehicle.soc_start)
        return max(0.0, min(1.0, (self.soc - self.vehicle.soc_start) / span))


@dataclass(slots=True)
class Charger:
    id: str
    name: str
    rated_kw: float
    pos_x: float
    pos_z: float
    state: str = "idle"               # idle | arriving | charging | done | fault
    session_id: str | None = None
    p: float = 0.0
    total_kwh: float = 0.0
    blocked_until: datetime | None = None
    fault_id: str | None = None
    limit_kw: float | None = None       # 命令下发的功率上限；None = 额定

    @property
    def available(self) -> bool:
        return self.state == "idle"


@dataclass(slots=True)
class Bess:
    soc: float = STATION["bess_soc_init"]
    p: float = 0.0                  # 正 = 放电，负 = 充电
    state: str = "standby"          # standby | charging | discharging | derated
    t_cell: float = STATION["bess_cell_c"]
    cycles: float = 0.0
    throughput_kwh: float = 0.0
    # 命令下发的短期功率覆盖：>0 放电，<0 充电；到期自动失效
    override_kw: float | None = None
    override_until: datetime | None = None
    override_by: str | None = None
    override_reason: str = ""


@dataclass(slots=True)
class StationCounters:
    arrivals: int = 0
    accepted: int = 0
    rejected: int = 0
    completed: int = 0
    aborted: int = 0
    cost_today: float = 0.0
    pv_energy_today: float = 0.0
    ev_energy_today: float = 0.0
    import_energy_today: float = 0.0
    export_energy_today: float = 0.0
    peak_demand: float = 0.0

    def reset(self) -> None:
        self.arrivals = 0
        self.accepted = 0
        self.rejected = 0
        self.completed = 0
        self.aborted = 0
        self.cost_today = 0.0
        self.pv_energy_today = 0.0
        self.ev_energy_today = 0.0
        self.import_energy_today = 0.0
        self.export_energy_today = 0.0
        self.peak_demand = 0.0
