"""Agent 会话对象与 trace 落盘。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from ..kernel.events import new_id


@dataclass
class AgentSession:
    id: str
    trigger: str
    actor: str
    created_at: str
    t_virtual: str | None = None
    status: str = "running"          # running | paused | needs_approval | done | failed | max_steps
    model: str = "policy"
    anomaly_id: str | None = None
    prompt: str | None = None
    messages: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    pending: dict | None = None
    final: str | None = None
    usage: dict = field(default_factory=dict)
    error: str | None = None
    allow_write: bool = False
    approved_by: str | None = None
    intent: dict | None = None
    adjustment_policy: str | None = None

    @property
    def id_short(self) -> str:
        return self.id[-8:]

    def to_dict(self) -> dict:
        return asdict(self)


def new_session(trigger: str, actor: str, *, model: str,
                prompt: str | None = None,
                anomaly_id: str | None = None,
                t_virtual: str | None = None,
                intent: dict | None = None,
                adjustment_policy: str | None = None) -> AgentSession:
    return AgentSession(
        id=new_id("as"),
        trigger=trigger,
        actor=actor,
        created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        t_virtual=t_virtual,
        model=model,
        prompt=prompt,
        anomaly_id=anomaly_id,
        intent=intent,
        adjustment_policy=adjustment_policy,
    )


def write_trace(session: AgentSession, trace_dir: Path) -> Path:
    trace_dir.mkdir(parents=True, exist_ok=True)
    path = trace_dir / f"{session.id}.json"
    path.write_text(
        json.dumps(session.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path
