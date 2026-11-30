"""异常事件：随机发生、有限时长、有明确影响。

不是"为了有异常而异常"，每类异常都会改世界：
    charger.fault   某台桩停用，正在充的会话中止
    bess.over_temp  PCS 降额到 25%
    pv.cloud_drop   光伏出力乘 0.35
    grid.overload   充电负荷乘 0.70

异常本身也是一条事件（anomaly.raised / anomaly.cleared），
仿真器负责把影响落到设备状态上。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from ..config import ANOMALY_SPECS, KERNEL

SUBJECT_OF = {
    "bess.over_temp": "BESS-01",
    "pv.cloud_drop": "PV-01",
    "grid.overload": "TR-01",
}


@dataclass(slots=True)
class Anomaly:
    id: str
    kind: str
    subject: str
    severity: str
    detail: str
    raised_at: datetime
    until: datetime
    duration_s: int

    def raised_payload(self) -> dict:
        return {
            "anomaly_id": self.id,
            "kind": self.kind,
            "subject": self.subject,
            "severity": self.severity,
            "detail": self.detail,
            "duration_s": self.duration_s,
            "until": self.until.isoformat(timespec="seconds"),
        }

    def cleared_payload(self) -> dict:
        return {
            "anomaly_id": self.id,
            "kind": self.kind,
            "subject": self.subject,
            "duration_s": self.duration_s,
        }

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "subject": self.subject,
            "severity": self.severity,
            "detail": self.detail,
            "raised_at": self.raised_at.isoformat(timespec="seconds"),
            "until": self.until.isoformat(timespec="seconds"),
            "duration_s": self.duration_s,
        }


class AnomalyEngine:
    def __init__(self, rng: np.random.Generator) -> None:
        self.rng = rng
        self.active: list[Anomaly] = []
        self.raised_total = 0
        self.cleared_total = 0

    def update(self, now: datetime, dt: float, charger_ids: list[str]) -> tuple[list[Anomaly], list[Anomaly]]:
        cleared = [a for a in self.active if now >= a.until]
        self.active = [a for a in self.active if now < a.until]
        self.cleared_total += len(cleared)

        raised: list[Anomaly] = []
        if len(self.active) < int(KERNEL["anomaly_max_active"]):
            hazard = float(KERNEL["anomaly_per_day"]) / 86400.0
            if self.rng.random() < 1.0 - math.exp(-hazard * dt):
                kind = self._pick_kind(charger_ids)
                if kind is not None:
                    raised.append(self._make(kind, now, charger_ids))
                    self.active.append(raised[-1])
                    self.raised_total += 1
        return raised, cleared

    def _pick_kind(self, charger_ids: list[str]) -> str | None:
        kinds = list(ANOMALY_SPECS)
        weights = np.array([ANOMALY_SPECS[k]["weight"] for k in kinds], dtype=float)
        weights /= weights.sum()

        busy_subjects = {a.subject for a in self.active}
        for _ in range(6):
            kind = str(self.rng.choice(kinds, p=weights))
            if kind == "charger.fault":
                candidates = [c for c in charger_ids if c not in busy_subjects]
                if not candidates:
                    continue
            else:
                if SUBJECT_OF[kind] in busy_subjects:
                    continue
            return kind
        return None

    def _make(self, kind: str, now: datetime, charger_ids: list[str]) -> Anomaly:
        spec = ANOMALY_SPECS[kind]
        lo, hi = spec["duration"]
        duration = int(self.rng.integers(int(lo), int(hi)))
        if kind == "charger.fault":
            busy = {a.subject for a in self.active}
            candidates = [c for c in charger_ids if c not in busy]
            subject = str(self.rng.choice(candidates))
        else:
            subject = SUBJECT_OF[kind]
        return Anomaly(
            id=f"anom_{self.raised_total + 1:05d}",
            kind=kind,
            subject=subject,
            severity=str(spec["severity"]),
            detail=str(spec["detail"]),
            raised_at=now,
            until=now + timedelta(seconds=duration),
            duration_s=duration,
        )

    # ---------- 对世界的影响 ----------
    def effects(self) -> dict:
        kinds = {a.kind for a in self.active}
        return {
            "pv_factor": 0.35 if "pv.cloud_drop" in kinds else 1.0,
            "bess_factor": 0.25 if "bess.over_temp" in kinds else 1.0,
            "ev_factor": 0.70 if "grid.overload" in kinds else 1.0,
            "faulted_chargers": {
                a.subject for a in self.active if a.kind == "charger.fault"
            },
        }

    def by_id(self, anomaly_id: str) -> Anomaly | None:
        for a in self.active:
            if a.id == anomaly_id:
                return a
        return None

    def force(self, kind: str, now: datetime, charger_ids: list[str], *,
              subject: str | None = None,
              duration_s: int | None = None) -> Anomaly:
        """人工/场景注入：跳过概率，直接生成一条异常。"""
        if kind not in ANOMALY_SPECS:
            raise ValueError(f"未知异常类型: {kind}")
        spec = ANOMALY_SPECS[kind]
        if duration_s is None:
            lo, hi = spec["duration"]
            duration_s = int(self.rng.integers(int(lo), int(hi)))
        duration_s = max(10, int(duration_s))

        if subject is None:
            if kind == "charger.fault":
                busy = {a.subject for a in self.active}
                candidates = [c for c in charger_ids if c not in busy]
                if not candidates:
                    raise ValueError("没有可注入故障的空闲充电桩")
                subject = str(self.rng.choice(candidates))
            else:
                subject = SUBJECT_OF[kind]

        a = Anomaly(
            id=f"anom_{self.raised_total + 1:05d}",
            kind=kind,
            subject=subject,
            severity=str(spec["severity"]),
            detail=str(spec["detail"]),
            raised_at=now,
            until=now + timedelta(seconds=duration_s),
            duration_s=duration_s,
        )
        self.active.append(a)
        self.raised_total += 1
        return a
