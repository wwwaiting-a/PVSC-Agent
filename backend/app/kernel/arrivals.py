"""车辆到达：非齐次泊松 + 需求因子 + 三层护栏。

为什么要三层：
1. 基础到达率按小时给出（早晚高峰），但真实需求不会精确等于曲线；
2. 站内排队会反过来抑制新到达（满桩时车流自然下降）；
3. 再硬的护栏兜底：单 tick、10 分钟窗口、小时窗口都有上限，
   避免泊松抽样偶尔抽出"一分钟来 10 辆"这种不合理的尖峰。

所有随机数都来自独立的 arrivals 流，不消耗 vehicle / anomaly 流。
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta

import numpy as np

from ..config import ARRIVAL_RATE, ARRIVAL_SCALE, KERNEL

N_CHARGERS = 6


class ArrivalModel:
    def __init__(self, rng: np.random.Generator, scale: float = ARRIVAL_SCALE) -> None:
        self.rng = rng
        self.scale = float(scale)
        self._hour_key: str | None = None
        self._hour_factor = 1.0
        self._recent: deque[datetime] = deque()
        self._attempt_hour: str | None = None
        self._hour_attempts = 0
        self.total_attempts = 0
        self.peak_hour_attempts = 0
        self.max_10min_seen = 0

    # ---------- 需求因子 ----------
    def hour_factor(self, now: datetime) -> float:
        key = now.strftime("%Y-%m-%dT%H")
        if key != self._hour_key:
            self._hour_key = key
            self._hour_factor = float(np.clip(self.rng.normal(1.0, 0.10), 0.78, 1.22))
        return self._hour_factor

    def intensity(self, now: datetime, *, queue_len: int, busy: int, idle: int) -> float:
        """kW 意义上的"辆/小时"，已含需求因子与拥挤反馈。"""
        base = ARRIVAL_RATE[now.hour] * self.scale * self.hour_factor(now)

        if queue_len >= 6:
            factor = 0.15
        elif queue_len >= 3:
            factor = 0.50
        elif queue_len >= 1:
            factor = 0.80
        elif idle >= N_CHARGERS:
            factor = 1.15
        else:
            factor = 1.0
        return max(0.0, base * factor)

    # ---------- 抽样 ----------
    def draw(self, now: datetime, dt: float, *, queue_len: int, busy: int, idle: int) -> int:
        lam = self.intensity(now, queue_len=queue_len, busy=busy, idle=idle)
        n = int(self.rng.poisson(lam * dt / 3600.0))

        # 单 tick 上限：30 s 步长最多 1 辆，300 s 步长最多 3 辆
        tick_cap = max(1, int(dt // 120) + 1)
        n = min(n, tick_cap)

        # 任意 10 分钟窗口上限
        cutoff = now - timedelta(minutes=10)
        while self._recent and self._recent[0] < cutoff:
            self._recent.popleft()
        n = min(n, max(0, int(KERNEL["max_arrivals_10min"]) - len(self._recent)))

        # 小时窗口上限（用独立的 key，避免被 hour_factor 提前重置）
        hour_key = now.strftime("%Y-%m-%dT%H")
        if hour_key != self._attempt_hour:
            self._attempt_hour = hour_key
            self._hour_attempts = 0
        n = min(n, max(0, int(KERNEL["max_arrivals_hour"]) - self._hour_attempts))

        if n > 0:
            for _ in range(n):
                self._recent.append(now)
            self._hour_attempts += n
            self.total_attempts += n
            self.peak_hour_attempts = max(self.peak_hour_attempts, self._hour_attempts)
            self.max_10min_seen = max(self.max_10min_seen, len(self._recent))
        return n

    # ---------- 统计 ----------
    @staticmethod
    def expected_daily() -> float:
        return float(sum(ARRIVAL_RATE) * ARRIVAL_SCALE)

    def max_recent_10min(self) -> int:
        return len(self._recent)
