"""持续运行的异常检测服务。

原则：
* 只读 Simulator 的可观测快照（温度、桩状态、光伏因子、关口负载率）；
* 不读 anomaly_id / 注入标签 / sim.anomalies；
* 连续 N 个采样满足条件才确认，连续 M 个正常才清除；
* 发现后写 anomaly.detected，由 AnomalyWatcher 唤起 PolicyModel。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass
class Detection:
    id: str
    kind: str
    subject: str
    severity: str
    detail: str
    confidence: float
    evidence: dict = field(default_factory=dict)
    t_detected: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "anomaly_id": self.id,
            "kind": self.kind,
            "subject": self.subject,
            "severity": self.severity,
            "detail": self.detail,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "t_detected": self.t_detected,
            "t_virtual": self.t_detected,
            "source": "detected",
        }


class DetectionService:
    def __init__(self, sim, store, *, interval: float = 1.0,
                 confirm_samples: int = 2, clear_samples: int = 3) -> None:
        self.sim = sim
        self.store = store
        self.interval = interval
        self.confirm_samples = confirm_samples
        self.clear_samples = clear_samples
        self.active: dict[tuple[str, str], Detection] = {}
        self._bad: dict[tuple[str, str], int] = {}
        self._good: dict[tuple[str, str], int] = {}
        self._seq = 0
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    async def run(self) -> None:
        while True:
            if getattr(self.sim, "ended", False):
                print("[detector] horizon reached; detector stopped")
                break
            await asyncio.sleep(self.interval)
            if getattr(self.sim, "paused", False):
                continue
            try:
                self.scan()
            except Exception as exc:
                print("[detector] scan failed:", type(exc).__name__, exc)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    def to_list(self) -> list[dict]:
        return [d.to_dict() for d in self.active.values()]

    # ------------------------------------------------------------------
    # 检测
    # ------------------------------------------------------------------
    def scan(self) -> None:
        s = self.sim.snapshot()
        signals: list[dict] = []

        b = s.get("bess") or {}
        t_cell = float(b.get("t_cell") or 0.0)
        signals.append({
            "key": ("bess.over_temp", "BESS-01"),
            "kind": "bess.over_temp",
            "subject": "BESS-01",
            "severity": "critical",
            "detail": f"电芯温度 {t_cell:.1f}℃ ≥ 40℃",
            "abnormal": t_cell >= 40.0,
            "confidence": min(1.0, 0.6 + max(0.0, t_cell - 40.0) / 20.0),
            "evidence": {"t_cell": round(t_cell, 1), "threshold": 40.0,
                         "soc": b.get("soc"), "p_kw": b.get("p")},
        })

        for c in s.get("chargers") or []:
            state = str(c.get("state") or "")
            signals.append({
                "key": ("charger.fault", str(c.get("id"))),
                "kind": "charger.fault",
                "subject": str(c.get("id")),
                "severity": "warning",
                "detail": f"{c.get('id')} 状态 {state}，疑似功率模块/通信故障",
                "abnormal": state == "fault",
                "confidence": 0.95,
                "evidence": {"state": state, "p_kw": c.get("p"),
                             "limit_kw": c.get("limit_kw")},
            })

        pv = s.get("pv") or {}
        factor = float(pv.get("factor") or 1.0)
        signals.append({
            "key": ("pv.cloud_drop", "PV-01"),
            "kind": "pv.cloud_drop",
            "subject": "PV-01",
            "severity": "info",
            "detail": f"光伏出力因子 {factor:.2f} < 0.60，疑似云层遮挡",
            "abnormal": factor < 0.60,
            "confidence": min(1.0, 0.5 + max(0.0, 0.60 - factor)),
            "evidence": {"factor": round(factor, 3), "p_kw": pv.get("p"),
                         "irradiance": pv.get("irradiance")},
        })

        st = s.get("station") or {}
        load_rate = float(st.get("load_rate") or 0.0)
        grid_alarm = bool(st.get("grid_alarm"))
        signals.append({
            "key": ("grid.overload", "TR-01"),
            "kind": "grid.overload",
            "subject": "TR-01",
            "severity": "warning",
            "detail": (f"变压器负载率 {load_rate:.2f} ≥ 0.85"
                       if not grid_alarm else
                       f"变压器保护告警，负载率 {load_rate:.2f}"),
            "abnormal": grid_alarm or load_rate >= 0.85,
            "confidence": min(1.0, 0.5 + max(0.0, load_rate - 0.85) * 2)
            if not grid_alarm else 0.95,
            "evidence": {"load_rate": round(load_rate, 4),
                         "p_grid": st.get("p_grid"),
                         "grid_alarm": grid_alarm,
                         "transformer_kw": st.get("transformer_kw")},
        })

        for sig in signals:
            key = sig["key"]
            if sig["abnormal"]:
                self._good[key] = 0
                self._bad[key] = self._bad.get(key, 0) + 1
                if key not in self.active and self._bad[key] >= self.confirm_samples:
                    self._raise(sig)
            else:
                self._bad[key] = 0
                self._good[key] = self._good.get(key, 0) + 1
                if key in self.active and self._good[key] >= self.clear_samples:
                    self._clear(key)

    def _raise(self, sig: dict) -> None:
        key = sig["key"]
        self._seq += 1
        d = Detection(
            id=f"det_{self._seq:05d}",
            kind=sig["kind"],
            subject=sig["subject"],
            severity=sig["severity"],
            detail=sig["detail"],
            confidence=round(float(sig["confidence"]), 3),
            evidence=sig["evidence"],
            t_detected=self.sim.t_virtual.isoformat(timespec="seconds"),
        )
        self.active[key] = d
        self.sim.record_events([("anomaly.detected", d.subject, {
            **d.to_dict(),
            "reason": "persistent_telemetry_pattern",
        })])
        print(f"[detector] detected {d.kind} {d.subject} confidence={d.confidence}")

    def _clear(self, key: tuple[str, str]) -> None:
        d = self.active.pop(key, None)
        if d is None:
            return
        self.sim.record_events([("anomaly.cleared", d.subject, {
            "anomaly_id": d.id,
            "detection_id": d.id,
            "kind": d.kind,
            "subject": d.subject,
            "reason": "telemetry_normal",
            "source": "detected",
        })])
        print(f"[detector] cleared {d.kind} {d.subject}")
