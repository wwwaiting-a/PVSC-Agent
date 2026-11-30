"""实时运行器：墙钟 200 ms 一步，虚拟时间按倍速推进。

和离线 `run_for()` 共用同一个 Simulator；区别只在于
每次 step 的 dt 由 speed × tick_wall 决定。
"""

from __future__ import annotations

import asyncio

from .bus import EventBus
from .simulator import Simulator


class KernelRuntime:
    def __init__(self, sim: Simulator, bus: EventBus, tick_wall: float = 0.2) -> None:
        self.sim = sim
        self.bus = bus
        self.tick_wall = tick_wall
        self._task: asyncio.Task | None = None
        self._ticks = 0

    async def run(self) -> None:
        while True:
            if self.sim.ended:
                print("[kernel] horizon reached; simulation stopped")
                break
            await asyncio.sleep(self.tick_wall)
            if self.sim.paused:
                continue
            try:
                self.sim.step(self.sim.speed * self.tick_wall)
            except Exception as exc:                     # 单步失败不打断孪生
                print("[kernel] tick failed:", type(exc).__name__, exc)
                continue
            self._ticks += 1
            # 每个 tick 都推一帧状态：高倍速下单步可能推进几分钟，
            # 隔几个 tick 再推会让界面时钟明显落后于事件时间。
            if self.bus.client_count:
                self.bus.publish({"kind": "state", "data": self.sim.snapshot()})
            if self.sim.ended:
                print("[kernel] horizon reached; simulation stopped")
                break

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

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()
