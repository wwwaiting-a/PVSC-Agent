"""新仓库的最小后端。

现在只做三件事：
1. 健康检查，明确告诉前端"骨架阶段，内核还没接"；
2. 把继承来的日前 LP 暴露成只读接口；
3. 托管已构建的前端（如果 frontend/dist 存在）。

世界模型、事件流、命令执行器、Agent Harness 都还没进来，
模块边界见根目录 ARCHITECTURE.md。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import STATION, VEHICLES
from .models.lp_plan import PLAN_PATH, build_day_ahead, load_plan

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"

app = FastAPI(title="PVSC-Agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "stage": "skeleton",
        "plan_ready": PLAN_PATH.exists(),
        "t_server": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


@app.get("/api/catalog")
def catalog() -> dict:
    """站级参数与充电桩位表；LP 与未来的世界模型共用这份配置。"""
    chargers = [
        {"id": f"DC-{i + 1:02d}", "name": f"{i + 1} 号桩",
         "rated_kw": STATION["charger_kw"], "pos_x": -10.0 + i * 5.0, "pos_z": 2.2}
        for i in range(STATION["charger_count"])
    ]
    return {"station": STATION, "vehicles": VEHICLES, "chargers": chargers}


@app.get("/api/plan")
def plan() -> dict:
    """日前 LP 计划（96 段 × 15 min）。没有现成文件就现场解一次。"""
    data = load_plan()
    if data is None:
        data = build_day_ahead(datetime(2026, 11, 10, 0, 0))
    if not data:
        raise HTTPException(503, "LP 求解失败")
    return data


@app.get("/")
def index():
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return {
        "service": "PVSC-Agent",
        "stage": "skeleton",
        "hint": "前端未构建：cd frontend && npm install && npm run build",
        "docs": "/docs",
    }


if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
