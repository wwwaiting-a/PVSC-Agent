"""领域事件模型与类型注册表。

约束：
* 事件只追加，不修改；seq 是唯一排序/续传依据。
* type 必须在 EVENT_TYPES 里，避免"随手写个字符串"污染事件流。
* payload 必须可 JSON 序列化（datetime 一律先转 ISO 字符串）。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

EVENT_TYPES = frozenset({
    # 时钟 / 内核
    "clock.speed", "clock.paused",
    "kernel.error", "kernel.horizon_reached",
    # 车辆与充电会话
    "session.requested", "session.rejected", "session.started",
    "session.plugged", "session.completed", "session.ended", "session.aborted",
    # 设备
    "charger.state_changed", "bess.state_changed", "bess.override_cleared",
    # 命令
    "command.requested", "command.validated", "command.applied",
    "command.verified", "command.rejected", "command.compensated",
    # 智能体
    "agent.session.started", "agent.step", "agent.tool_call",
    "agent.proposal", "agent.approved", "agent.rejected", "agent.final",
    "agent.paused", "agent.resumed", "agent.error",
    # Structured parameter-intent fidelity guard (opt-in)
    "intent.evaluated",
    # 外部动作
    "notification.sent",
    # 异常
    "anomaly.detected", "anomaly.raised", "anomaly.cleared",
    # 站级
    "station.derated",
    # 快照
    "state.snapshot",
})


@dataclass(slots=True)
class Event:
    seq: int
    t_virtual: str
    t_wall: str
    type: str
    subject: str | None
    payload: dict = field(default_factory=dict)
    mode: str = "measured"

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "t_virtual": self.t_virtual,
            "t_wall": self.t_wall,
            "type": self.type,
            "subject": self.subject,
            "payload": self.payload,
            "mode": self.mode,
        }


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"
