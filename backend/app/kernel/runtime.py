"""进程级运行时单例，给 API 层用。"""

from __future__ import annotations

from .bus import EventBus
from .runner import KernelRuntime
from .simulator import Simulator
from .store import EventStore


class Runtime:
    store: EventStore | None = None
    sim: Simulator | None = None
    bus: EventBus | None = None
    runner: KernelRuntime | None = None


rt = Runtime()
