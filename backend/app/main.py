"""PVSC-Agent 最小后端。

已有：
* 继承的日前 LP（只读接口）
* 孪生内核：虚拟时钟、车辆到达、充电会话、异常、SQLite 事件流
* SSE：event / state 两类帧

还没接：
* 命令执行器 / 工具层 / Agent Harness
* 前端的新视图（现有 UI 仍按旧 TwinState 结构消费 state 帧）
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import STATION, VEHICLES
from .kernel.bus import EventBus
from .kernel.events import EVENT_TYPES
from .kernel.runner import KernelRuntime
from .kernel.runtime import rt
from .kernel.simulator import Simulator
from .kernel.store import EventStore
from .models.lp_plan import PLAN_PATH, build_day_ahead, load_plan

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"
DB_PATH = ROOT / "backend" / "data" / "kernel.db"


@asynccontextmanager
async def lifespan(app: FastAPI):
    reset = os.getenv("KERNEL_RESET", "1") != "0"
    store = EventStore(DB_PATH, reset=reset)
    bus = EventBus()
    sim = Simulator(store, bus)
    runner = KernelRuntime(sim, bus)

    rt.store, rt.bus, rt.sim, rt.runner = store, bus, sim, runner
    runner.start()
    print(f"[kernel] ready  t={sim.t_virtual.isoformat(timespec='seconds')}  "
          f"events={store.last_seq()}  reset={reset}")
    try:
        yield
    finally:
        await runner.stop()
        store.close()


app = FastAPI(title="PVSC-Agent", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _need_kernel() -> None:
    if rt.sim is None or rt.store is None or rt.runner is None:
        raise HTTPException(503, "kernel not ready")


# ---------------------------------------------------------------- 基础
@app.get("/api/health")
async def health() -> dict:
    return {
        "ok": True,
        "stage": "kernel",
        "plan_ready": PLAN_PATH.exists(),
        "t_virtual": rt.sim.t_virtual.isoformat(timespec="seconds") if rt.sim else None,
        "last_seq": rt.store.last_seq() if rt.store else 0,
        "clients": rt.bus.client_count if rt.bus else 0,
        "t_server": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


@app.get("/api/catalog")
def catalog() -> dict:
    chargers = [
        {"id": f"DC-{i + 1:02d}", "name": f"{i + 1} 号桩",
         "rated_kw": STATION["charger_kw"], "pos_x": -10.0 + i * 5.0, "pos_z": 2.2}
        for i in range(STATION["charger_count"])
    ]
    return {"station": STATION, "vehicles": VEHICLES, "chargers": chargers,
            "event_types": sorted(EVENT_TYPES)}


# ---------------------------------------------------------------- LP
@app.get("/api/plan")
def plan() -> dict:
    data = load_plan()
    if data is None:
        data = build_day_ahead(datetime(2026, 11, 10, 0, 0))
    if not data:
        raise HTTPException(503, "LP 求解失败")
    return data


# ---------------------------------------------------------------- 内核
@app.get("/api/kernel/state")
async def kernel_state() -> dict:
    _need_kernel()
    return rt.sim.snapshot()


# 兼容旧前端：/api/state 与 /api/kernel/state 同义
@app.get("/api/state")
async def compat_state() -> dict:
    return await kernel_state()


@app.get("/api/kernel/events")
async def kernel_events(since: int = Query(0, ge=0),
                        limit: int = Query(200, ge=1, le=1000)) -> list[dict]:
    _need_kernel()
    return [e.to_dict() for e in rt.store.since(since, limit)]


@app.get("/api/events")
async def compat_events(since: int = Query(0, ge=0),
                        limit: int = Query(200, ge=1, le=1000)) -> list[dict]:
    return await kernel_events(since, limit)


SERIES_KEYS = {
    "p_pv": "pv",
    "p_ev": "ev",
    "p_bess": "bess",
    "p_grid": "grid",
    "soc": "soc",
    "load_rate": "load_rate",
    "price": "price",
}


@app.get("/api/series")
async def series(metrics: str = Query("p_pv,p_ev,p_bess,p_grid"),
                 limit: int = Query(600, ge=10, le=5000)) -> dict:
    _need_kernel()
    keys = [m.strip() for m in metrics.split(",") if m.strip()]
    out: dict[str, list] = {m: [] for m in keys}
    rows = rt.store.by_type("state.snapshot", limit)
    for e in rows:
        for m in keys:
            k = SERIES_KEYS.get(m)
            if k is not None and k in e.payload:
                out[m].append([e.t_virtual, e.payload[k]])
    return out


@app.get("/api/kernel/stats")
async def kernel_stats() -> dict:
    _need_kernel()
    return {
        "store": rt.store.stats(),
        "counters": {
            "arrivals": rt.sim.counters.arrivals,
            "accepted": rt.sim.counters.accepted,
            "rejected": rt.sim.counters.rejected,
            "completed": rt.sim.counters.completed,
            "aborted": rt.sim.counters.aborted,
            "ev_energy_today": round(rt.sim.counters.ev_energy_today, 2),
            "pv_energy_today": round(rt.sim.counters.pv_energy_today, 2),
            "cost_today": round(rt.sim.counters.cost_today, 2),
            "peak_demand": round(rt.sim.counters.peak_demand, 1),
        },
        "arrivals": {
            "expected_daily": rt.sim.arrivals.expected_daily(),
            "attempts": rt.sim.arrivals.total_attempts,
            "peak_hour_attempts": rt.sim.arrivals.peak_hour_attempts,
            "max_10min_seen": rt.sim.arrivals.max_10min_seen,
            "current_10min": rt.sim.arrivals.max_recent_10min(),
        },
        "anomalies": {
            "active": len(rt.sim.anomalies.active),
            "raised_total": rt.sim.anomalies.raised_total,
            "cleared_total": rt.sim.anomalies.cleared_total,
        },
    }


class SpeedBody(BaseModel):
    speed: float


class PauseBody(BaseModel):
    paused: bool


@app.post("/api/kernel/speed")
async def kernel_speed(body: SpeedBody) -> dict:
    _need_kernel()
    return {"speed": rt.sim.set_speed(body.speed)}


@app.post("/api/kernel/pause")
async def kernel_pause(body: PauseBody) -> dict:
    _need_kernel()
    return {"paused": rt.sim.set_paused(body.paused)}


# 兼容旧前端的控制路径
@app.post("/api/control/speed")
async def compat_speed(body: SpeedBody) -> dict:
    _need_kernel()
    return {"speed": rt.sim.set_speed(body.speed)}


@app.post("/api/control/pause")
async def compat_pause(body: PauseBody) -> dict:
    _need_kernel()
    return {"paused": rt.sim.set_paused(body.paused)}


class DispatchBody(BaseModel):
    mode: str


@app.post("/api/control/dispatch")
def compat_dispatch(body: DispatchBody) -> dict:
    # LP 调度还没接到内核；先返回当前模式，避免旧前端按钮报错。
    return {"mode": "rule", "requested": body.mode,
            "note": "LP dispatch 将在 tools 层接入"}


# ---------------------------------------------------------------- SSE
def _stream_response(request: Request, since: int) -> StreamingResponse:
    _need_kernel()
    bus, store, sim = rt.bus, rt.store, rt.sim

    async def gen():
        q = bus.subscribe()
        try:
            yield "retry: 2000\n\n"
            last_id = request.headers.get("last-event-id")
            if last_id and last_id.isdigit():
                start = int(last_id)
            else:
                start = max(int(since), store.last_seq() - 30)
            for ev in store.since(start, 200):
                yield _sse("event", ev.seq, ev.to_dict())
            yield _sse("state", None, sim.snapshot())

            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if msg["kind"] == "state":
                    yield _sse("state", None, msg["data"])
                else:
                    ev = msg["data"]
                    yield _sse("event", ev.get("seq"), ev)
        except asyncio.CancelledError:
            raise
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/api/kernel/stream")
async def kernel_stream(request: Request, since: int = 0):
    return _stream_response(request, since)


@app.get("/api/stream")
async def compat_stream(request: Request, since: int = 0):
    return _stream_response(request, since)


def _sse(event: str, seq: int | None, payload: dict) -> str:
    head = f"event: {event}\n"
    if seq is not None:
        head += f"id: {seq}\n"
    return f"{head}data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ---------------------------------------------------------------- 静态
@app.get("/")
def index():
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return {
        "service": "PVSC-Agent",
        "stage": "kernel",
        "hint": "前端未构建：cd frontend && npm install && npm run build",
        "docs": "/docs",
    }


if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
