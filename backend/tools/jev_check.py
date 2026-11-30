"""Jev 决策层的离线检查；不访问网络。"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.harness.jev import JevClient, JevDecision  # noqa: E402
from app.harness.model import PolicyModel  # noqa: E402


class FakeSim:
    t_virtual = datetime(2026, 11, 10, 8, 30)

    def snapshot(self):
        return {
            "t_virtual": self.t_virtual.isoformat(),
            "station": {"load_rate": 0.53, "p_grid": 403.0},
            "pv": {"p": 77.0},
            "bess": {"soc": 0.81, "p": -60.0, "t_cell": 42.0},
            "ev": {"queue": 4, "active": 5},
            "detections": [{
                "id": "det_00001", "kind": "bess.over_temp",
                "subject": "BESS-01", "severity": "critical",
                "detail": "电芯温度 42℃",
            }],
            "anomalies": [],
        }


class FakeJev:
    available = True
    name = "fake:jev"

    def __init__(self, strategy="notify_only", confidence=0.9, needs_human=False):
        self.strategy = strategy
        self.confidence = confidence
        self.needs_human = needs_human
        self.calls = 0

    async def decide(self, state, *, kind, strategies):
        self.calls += 1
        return JevDecision(
            strategy=self.strategy,
            confidence=self.confidence,
            severity=4,
            needs_human=self.needs_human,
            latency_ms=12.3,
            model="fake:jev",
        )


def first_tool(model):
    reply = asyncio.run(model.chat([], []))
    return reply.tool_calls[0].name, reply.meta


def main():
    ok = True

    # 1) 没有 Jev：默认策略
    name, meta = first_tool(PolicyModel(FakeSim()))
    print("1. no jev ->", name, meta)
    ok &= name == "notify_maintenance" and meta["decision"] == "policy"

    # 2) Jev 选择只通知
    jev = FakeJev("notify_only")
    model = PolicyModel(FakeSim(), jev=jev)
    name, meta = first_tool(model)
    print("2. jev notify_only ->", name, meta)
    ok &= name == "notify_maintenance" and meta["decision"] == "jev"
    ok &= meta["strategy"] == "notify_only"

    # 3) 同一异常缓存，不重复调用
    name2, _ = first_tool(model)
    print("3. cache calls ->", jev.calls)
    ok &= name2 == "notify_maintenance" and jev.calls == 1

    # 4) 低置信度退回默认策略
    name, meta = first_tool(PolicyModel(FakeSim(), jev=FakeJev("monitor", 0.3)))
    print("4. low confidence ->", name, meta)
    ok &= name == "notify_maintenance" and meta["decision"] == "policy"

    # 5) Jev 选择 monitor
    name, meta = first_tool(PolicyModel(FakeSim(), jev=FakeJev("monitor", 0.9)))
    print("5. jev monitor ->", name, meta)
    ok &= name == "read_anomalies"

    # 6) 解析官方 answers 结构
    data = {"answers": {"strategy": {"type": "choice", "choice": "derate_bess", "confidence": 0.88}}}
    parsed = JevClient._extract_choice(data, "strategy")
    conf = JevClient._extract_confidence(data, "strategy")
    print("6. parser ->", parsed, conf)
    ok &= parsed == "derate_bess" and abs(conf - 0.88) < 1e-6
    ok &= JevClient._extract_bool(
        {"answers": {"needs_human": {"type": "noul", "noul": 0.91}}}, "needs_human"
    ) is True

    # 7) needs_human=true 时只通知，不自动写
    name, meta = first_tool(PolicyModel(
        FakeSim(), jev=FakeJev("derate_bess", 0.95, needs_human=True)))
    print("7. needs_human ->", name, meta)
    ok &= name == "notify_maintenance" and meta.get("needs_human") is True

    print("RESULT:", "ALL PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
