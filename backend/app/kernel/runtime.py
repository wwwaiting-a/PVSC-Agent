"""进程级运行时单例，给 API 层用。"""

from __future__ import annotations

from ..commands import CommandExecutor
from ..tools import NotificationProvider, ToolRegistry
from ..harness import AgentHarness, AnomalyWatcher
from .bus import EventBus
from .runner import KernelRuntime
from .simulator import Simulator
from .store import EventStore


class Runtime:
    store: EventStore | None = None
    sim: Simulator | None = None
    bus: EventBus | None = None
    runner: KernelRuntime | None = None
    commands: CommandExecutor | None = None
    tools: ToolRegistry | None = None
    provider: NotificationProvider | None = None
    detector: object | None = None
    harness: AgentHarness | None = None
    auto_harness: AgentHarness | None = None
    watcher: AnomalyWatcher | None = None
    auto_approve: bool = False
    auto_run: bool = False
    auto_engine: str = "policy"
    jev: object | None = None


rt = Runtime()
