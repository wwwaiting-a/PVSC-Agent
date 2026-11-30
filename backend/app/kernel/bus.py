"""进程内事件总线（SSE 扇出）。

单事件循环里使用，不做跨线程同步；每个订阅者一个有限队列，
队列满时丢掉最旧的一条，保证慢客户端不会拖住仿真。
"""

from __future__ import annotations

import asyncio


class EventBus:
    def __init__(self, maxsize: int = 2000) -> None:
        self._subs: set[asyncio.Queue] = set()
        self._maxsize = maxsize

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self._maxsize)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, message: dict) -> None:
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                pass

    @property
    def client_count(self) -> int:
        return len(self._subs)
