"""命令模型：意图、校验、执行、回读、补偿。

命令是"意图"，事件是"事实"。任何写操作都必须经过这里，
不允许上层直接改 Engine/Simulator 的状态。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Command(BaseModel):
    action: str
    target: str | None = None
    params: dict = Field(default_factory=dict)
    actor: str = "operator"          # operator | agent | system
    approved_by: str | None = None
    reason: str = ""
    idempotency_key: str | None = None
    dry_run: bool = False


class CommandResult(BaseModel):
    ok: bool
    action: str
    command_id: str
    cached: bool = False
    code: str | None = None
    message: str | None = None
    intended: dict = Field(default_factory=dict)
    observed: dict = Field(default_factory=dict)
    delta: dict = Field(default_factory=dict)
    events: list[int] = Field(default_factory=list)


class CommandRejected(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
