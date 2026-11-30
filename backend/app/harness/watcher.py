"""异常 watcher：把 anomaly.raised 变成 Agent 会话。

默认自动授权（无人值守演示）。设置 AGENT_AUTO_APPROVE=0 后，
会话会停在 needs_approval，等人工调用 /api/agent/approve。
"""

from __future__ import annotations

import asyncio

from .loop import AgentHarness


class AnomalyWatcher:
    def __init__(self, harness: AgentHarness, store, *,
                 auto_approve: bool = True, interval: float = 2.0,
                 event_types: tuple[str, ...] = ("anomaly.detected",)) -> None:
        self.harness = harness
        self.store = store
        self.auto_approve = auto_approve
        self.interval = interval
        self.event_types = event_types
        self.seen: set[str] = set()
        self._task: asyncio.Task | None = None

    async def run(self) -> None:
        last = self.store.last_seq()
        while True:
            if getattr(self.harness.sim, "ended", False):
                print("[watcher] horizon reached; watcher stopped")
                break
            if getattr(self.harness.sim, "paused", False):
                await asyncio.sleep(self.interval)
                continue
            await asyncio.sleep(self.interval)
            try:
                events = self.store.since(last, 200)
            except Exception as exc:
                print("[watcher] read failed:", exc)
                continue
            if not events:
                continue
            last = events[-1].seq
            for e in events:
                if e.type not in self.event_types:
                    continue
                aid = str(e.payload.get("anomaly_id") or e.payload.get("detection_id") or "")
                if not aid or aid in self.seen:
                    continue
                self.seen.add(aid)
                if len(self.seen) > 500:
                    self.seen = set(list(self.seen)[-300:])
                try:
                    result = await self.harness.run(
                        trigger="anomaly", anomaly_id=aid,
                        auto_approve=self.auto_approve,
                    )
                    print(f"[watcher] anomaly {aid} -> {result.get('status')}")
                except Exception as exc:
                    print("[watcher] harness failed:", type(exc).__name__, exc)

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
