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
import shutil
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .commands import Command, CommandExecutor
from .config import AGENT, STATION, VEHICLES
from .detection import DetectionService
from .harness import (
    AgentHarness, AnomalyWatcher, DeepSeekAdapter, JevClient, PolicyModel,
)
from .kernel.bus import EventBus
from .kernel.events import EVENT_TYPES
from .kernel.runner import KernelRuntime
from .kernel.runtime import rt
from .kernel.simulator import Simulator
from .kernel.store import EventStore
from .metrics import compute_metrics
from .models.lp_plan import PLAN_PATH, build_day_ahead, load_plan
from .report import build_html, render_pdf
from .tools import NotificationProvider, ToolRegistry, TwinTools
from .usage import collect_usage

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"
DB_PATH = Path(os.getenv("KERNEL_DB", str(ROOT / "backend" / "data" / "kernel.db")))
TRACE_DIR = ROOT / "backend" / AGENT["trace_dir"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    reset = os.getenv("KERNEL_RESET", "1") != "0"
    auto_approve = os.getenv(
        "AGENT_AUTO_APPROVE", "1" if AGENT["auto_approve"] else "0"
    ) not in ("0", "false", "False")
    auto_run = os.getenv(
        "AGENT_AUTO_RUN", "1" if AGENT["auto_run"] else "0"
    ) not in ("0", "false", "False")
    auto_engine = os.getenv("AGENT_AUTO_ENGINE", "policy").strip().lower()
    if auto_engine not in ("policy", "llm"):
        auto_engine = "policy"

    store = EventStore(DB_PATH, reset=reset)
    bus = EventBus()
    sim = Simulator(store, bus)
    detector = DetectionService(sim, store)
    sim.detector = detector
    runner = KernelRuntime(sim, bus)
    commands = CommandExecutor(sim)
    provider = NotificationProvider(sim)
    tools = ToolRegistry()
    TwinTools(sim, store, commands, provider).register(tools)

    policy = PolicyModel(sim, jev=JevClient())
    ds = DeepSeekAdapter()
    model = ds if ds.available else policy
    max_steps = int(os.getenv("AGENT_MAX_STEPS", str(AGENT["max_steps"])))
    harness = AgentHarness(sim, store, tools, model, fallback=policy,
                           trace_dir=TRACE_DIR, max_steps=max_steps)
    # 自动异常默认走 PolicyModel：零 token；手动巡检仍用 DeepSeek
    if auto_engine == "llm":
        auto_harness = harness
    else:
        auto_harness = AgentHarness(sim, store, tools, policy, fallback=policy,
                                    trace_dir=TRACE_DIR, max_steps=max_steps)
    watcher = AnomalyWatcher(auto_harness, store, auto_approve=auto_approve)

    rt.store, rt.bus, rt.sim, rt.runner = store, bus, sim, runner
    rt.commands, rt.tools, rt.provider = commands, tools, provider
    rt.detector = detector
    rt.harness, rt.auto_harness = harness, auto_harness
    rt.watcher, rt.auto_approve = watcher, auto_approve
    rt.auto_engine, rt.auto_run = auto_engine, auto_run
    rt.jev = policy.jev

    runner.start()
    detector.start()
    if auto_run:
        watcher.start()
    print(f"[kernel] ready  t={sim.t_virtual.isoformat(timespec='seconds')}  "
          f"events={store.last_seq()}  reset={reset}  "
          f"horizon={sim.horizon_end.isoformat(timespec='seconds')}")
    print(f"[agent] model={model.name}  auto_run={auto_run}  "
          f"auto_engine={auto_engine}  auto_approve={auto_approve}  "
          f"tools={len(tools.names())}")
    try:
        yield
    finally:
        await watcher.stop()
        await detector.stop()
        await runner.stop()
        store.close()


app = FastAPI(title="PVSC-Agent", version="0.7.1", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _need_kernel() -> None:
    if rt.sim is None or rt.store is None or rt.runner is None:
        raise HTTPException(503, "kernel not ready")


def _need_running() -> None:
    _need_kernel()
    if rt.sim.paused:
        raise HTTPException(409, "仿真已暂停；继续后才能启动新会话或下发动作")
    if rt.sim.ended:
        days = f"{rt.sim.horizon_days:g}"
        raise HTTPException(
            409, f"{days} 日仿真已结束；重启服务后时钟会从第 1 天重新开始"
        )


# ---------------------------------------------------------------- 基础
@app.get("/api/health")
async def health() -> dict:
    return {
        "ok": True,
        "stage": "harness",
        "plan_ready": PLAN_PATH.exists(),
        "t_virtual": rt.sim.t_virtual.isoformat(timespec="seconds") if rt.sim else None,
        "last_seq": rt.store.last_seq() if rt.store else 0,
        "clients": rt.bus.client_count if rt.bus else 0,
        "agent_model": getattr(rt.harness.model, "name", None) if rt.harness else None,
        "horizon_end": rt.sim.horizon_end.isoformat(timespec="seconds") if rt.sim else None,
        "horizon_ended": bool(rt.sim.ended) if rt.sim else True,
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


@app.get("/api/metrics")
def metrics(day: str | None = Query(None)) -> dict:
    _need_kernel()
    try:
        return compute_metrics(rt.sim, rt.store, day)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/report/daily.pdf")
def daily_report(day: str | None = Query(None)):
    _need_kernel()
    try:
        m = compute_metrics(rt.sim, rt.store, day)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    usage = collect_usage(TRACE_DIR, _live_sessions())
    html = build_html(rt.sim, m, usage)
    tmpdir = Path(tempfile.mkdtemp(prefix="pvsc-daily-"))
    out = tmpdir / f"PVSC-report-{m['day']}.pdf"
    try:
        render_pdf(html, out)
    except Exception as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(503, f"PDF 生成失败: {exc}") from exc
    return FileResponse(
        out, media_type="application/pdf",
        filename=f"PVSC-report-{m['day']}.pdf",
        background=BackgroundTask(shutil.rmtree, tmpdir, ignore_errors=True),
    )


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


# ---------------------------------------------------------------- Agent / 命令
class AgentRunBody(BaseModel):
    prompt: str | None = None
    trigger: str = "manual"
    anomaly_id: str | None = None
    auto_approve: bool | None = None
    actor: str = "operator"


class AgentApproveBody(BaseModel):
    session_id: str
    approve: bool = True
    approved_by: str = "operator"


@app.get("/api/agent/tools")
def agent_tools() -> list[dict]:
    _need_kernel()
    return rt.tools.describe()


@app.get("/api/agent/config")
def agent_config() -> dict:
    _need_kernel()
    model = rt.harness.model
    return {
        "model": getattr(model, "name", model.__class__.__name__),
        "model_available": bool(getattr(model, "available", True)),
        "auto_approve": rt.auto_approve,
        "auto_run": rt.auto_run,
        "auto_engine": rt.auto_engine,
        "max_steps": rt.harness.max_steps,
        "tools": rt.tools.names(),
        "jev": rt.jev.status() if getattr(rt.jev, "status", None) else None,
        "maintenance_webhook": bool(rt.provider.maintenance_url),
        "dingtalk_webhook": bool(rt.provider.dingtalk_url),
    }


@app.post("/api/agent/run")
async def agent_run(body: AgentRunBody) -> dict:
    _need_running()
    auto = rt.auto_approve if body.auto_approve is None else body.auto_approve
    return await rt.harness.run(
        body.prompt, trigger=body.trigger, anomaly_id=body.anomaly_id,
        auto_approve=auto, actor=body.actor,
    )


@app.post("/api/agent/approve")
async def agent_approve(body: AgentApproveBody) -> dict:
    _need_running()
    for harness in _session_owners():
        if harness.get_session(body.session_id) is not None:
            return await harness.approve(
                body.session_id, approve=body.approve,
                approved_by=body.approved_by,
            )
    return {"ok": False, "error": "session_not_found"}


def _session_owners() -> list:
    owners = []
    for harness in (rt.harness, rt.auto_harness):
        if harness is not None and all(harness is not x for x in owners):
            owners.append(harness)
    return owners


def _live_sessions() -> list:
    rows = []
    for harness in _session_owners():
        rows.extend(harness.sessions.values())
    return rows


class AgentModeBody(BaseModel):
    auto_approve: bool


@app.post("/api/agent/mode")
async def agent_mode(body: AgentModeBody) -> dict:
    _need_kernel()
    rt.auto_approve = bool(body.auto_approve)
    if rt.watcher is not None:
        rt.watcher.auto_approve = rt.auto_approve
    return agent_config()


@app.get("/api/agent/usage")
def agent_usage() -> dict:
    _need_kernel()
    return collect_usage(TRACE_DIR, _live_sessions())


@app.get("/api/history/sessions")
def history_sessions(limit: int = Query(50, ge=1, le=200),
                     trigger: str | None = Query(None),
                     status: str | None = Query(None),
                     q: str | None = Query(None)) -> dict:
    _need_kernel()
    rows = rt.store.list_agent_sessions(limit=limit, trigger=trigger,
                                        status=status, q=q)
    return {"count": len(rows), "total": rt.store.count_agent_sessions(),
            "sessions": rows}


@app.get("/api/history/sessions/{session_id}")
def history_session(session_id: str) -> dict:
    _need_kernel()
    data = rt.store.get_agent_session(session_id)
    if data is None:
        for harness in _session_owners():
            data = harness.get_session(session_id)
            if data is not None:
                break
    if data is None:
        raise HTTPException(404, "session not found")
    return data


@app.get("/api/agent/sessions")
def agent_sessions(limit: int = Query(20, ge=1, le=100)) -> list[dict]:
    _need_kernel()
    rows: dict[str, dict] = {}
    for harness in _session_owners():
        for row in harness.list_sessions(limit):
            rows[row["id"]] = row
    ordered = sorted(rows.values(), key=lambda x: x.get("created_at", ""), reverse=True)
    return ordered[:limit]


@app.get("/api/agent/sessions/{session_id}")
def agent_session(session_id: str) -> dict:
    _need_kernel()
    for harness in _session_owners():
        session = harness.get_session(session_id)
        if session is not None:
            return session
    raise HTTPException(404, "session not found")


@app.post("/api/commands")
async def run_command(cmd: Command) -> dict:
    _need_running()
    return rt.commands.execute(cmd).model_dump()


@app.post("/api/kernel/queue/insert")
def insert_queue_vehicle() -> dict:
    _need_running()
    try:
        v = rt.sim.insert_vehicle()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {
        "ok": True,
        "vehicle": {
            "id": v.id, "plate": v.plate, "model": v.model_name,
            "soc_start": v.soc_start, "soc_target": v.soc_target,
            "priority": v.priority,
        },
        "queue_len": len(rt.sim.queue),
    }


class AnomalyInjectBody(BaseModel):
    kind: str
    subject: str | None = None
    duration_s: int | None = None


@app.post("/api/scenario/anomaly")
async def inject_anomaly(body: AnomalyInjectBody) -> dict:
    """场景/演示注入：直接生成一条异常，之后由 watcher 触发 Agent。"""
    _need_running()
    try:
        anomaly = rt.sim.inject_anomaly(
            body.kind, subject=body.subject, duration_s=body.duration_s,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return anomaly.to_dict()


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
