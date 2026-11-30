"""日前计划 LP（从旧项目 PVSC-Twin 继承，已与仿真引擎解耦）。

这是新仓库里唯一继承过来的"模型层"资产：论文问题一的时间展开网络流，
在站级尺度上重标定为 96 段 × 15 min。它不依赖旧项目的 Engine / Store，
可以单独运行：

    cd backend
    python -m app.models.lp_plan

论文原模型（问题一）：
    变量  b_t 购电量、C_t 充电量、D_t 放电量、W_t 弃光量、B_t 储电量
    目标  min Σ c_t · b_t
    约束  b_t - C_t + D_t - W_t = L_t - PV_t          （功率平衡）
          -η·C_t + D_t/η - B_t + B_{t+1} = 0          （SOC 递推）
          B_0 = B_n，B ∈ [B_min, B_max]，C,D ∈ [0, P·Δt]

站级改造：
    · 96 段 × 15 min（论文是 144 段 × 10 min，站级 15 min 够了）
    · 增加"上网"变量 E_t，按 0.38 元/kWh 结算（论文里光伏不允许上网）
    · 增加箱变容量约束 imp_t ≤ 760 kW × Δt
    · 终端 SOC 与初始 SOC 闭合，避免"最后一段把电放空"

求解器用 scipy 的 HiGHS，和论文一致。
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import lil_matrix

from ..config import (ARRIVAL_RATE, ARRIVAL_SCALE, EXPORT_PRICE, STATION,
                      TRANSFORMER_KW, tariff_at)

STEPS = 96
DT = 0.25                      # 每段小时数
PLAN_PATH = Path(__file__).resolve().parents[2] / "data" / "plan.json"

# 需量电费：38 元/kW/月，折算到一天
DEMAND_PRICE_MONTH = 38.0
DEMAND_PRICE_DAY = DEMAND_PRICE_MONTH / 30.0

# 一辆车平均要补的电量：车型加权容量 × 平均 SOC 增量
_MEAN_CAP = 0.14 * 17.3 + 0.24 * 44.9 + 0.22 * 60.0 + 0.18 * 85.4 + 0.14 * 75.0 + 0.08 * 102.7
MEAN_KWH_PER_CAR = _MEAN_CAP * (0.866 - 0.206)
MEAN_CHARGE_KW = 95.0           # 单枪平均功率（用于估算不会超过站容量）
THROUGHPUT_PENALTY = 0.01       # 元/kWh，抑制同时充放


def _step_time(day: datetime, t: int) -> datetime:
    return day + timedelta(minutes=15 * t)


def pv_profile(day: datetime) -> np.ndarray:
    """和 engine._env 完全一致的确定性光伏出力（kW）。"""
    out = np.zeros(STEPS)
    for t in range(STEPS):
        ts = _step_time(day, t)
        h = ts.hour + ts.minute / 60.0
        sunrise, sunset = 6.3, 17.7
        elev = math.sin(math.pi * (h - sunrise) / (sunset - sunrise)) if sunrise < h < sunset else 0.0
        tt = ts.timestamp() / 3600.0
        cloud = (0.82 + 0.10 * math.sin(tt * 0.7) + 0.06 * math.sin(tt * 2.3 + 1.2)
                 + 0.04 * math.sin(tt * 5.1 + 2.7))
        cloud = max(0.45, min(1.0, cloud))
        irr = max(0.0, 1000.0 * elev * cloud)
        ambient = 12.0 + 5.0 * math.sin((h - 9.0) / 24.0 * 2 * math.pi)
        tmod = ambient + irr / 800.0 * 22.0
        derate = 1.0 + (-0.0038) * (tmod - 25.0)
        out[t] = max(0.0, STATION["pv_kwp"] * irr / 1000.0 * derate * 0.985)
    return out


def ev_profile(day: datetime) -> np.ndarray:
    """期望充电负荷（kW）：到达率 × 单车平均补电量，按小时摊到 15 分钟段。"""
    out = np.zeros(STEPS)
    cap = STATION["charger_count"] * STATION["charger_kw"]
    for t in range(STEPS):
        ts = _step_time(day, t)
        lam = ARRIVAL_RATE[ts.hour] * ARRIVAL_SCALE          # 辆/小时
        p = lam * MEAN_KWH_PER_CAR
        out[t] = min(cap, max(0.0, p))
    # 轻微平滑，避免阶梯感（相邻段 7:3 加权）
    smooth = out.copy()
    for t in range(1, STEPS - 1):
        smooth[t] = 0.15 * out[t - 1] + 0.70 * out[t] + 0.15 * out[t + 1]
    return smooth


def build_day_ahead(day: datetime, soc_start_kwh: float | None = None,
                    load_kw: np.ndarray | list[float] | None = None,
                    pv_kw: np.ndarray | list[float] | None = None) -> dict:
    """求解 96 段日前 LP。

    load_kw / pv_kw 允许外部注入（未来的世界模型、历史实测、情景预测都可以）；
    缺省时用解析式 ev_profile + 确定性 pv_profile，保证模型可单独运行。
    """
    n = STEPS
    pv_src = pv_profile(day) if pv_kw is None else np.asarray(pv_kw, dtype=float)
    if pv_src.shape != (n,):
        raise ValueError(f"pv_kw 需要 {n} 段，实际 {pv_src.shape}")
    pv = pv_src * DT                                # kWh / 段

    if load_kw is None:
        load = (ev_profile(day) + STATION["aux_kw"]) * DT
    else:
        load_src = np.asarray(load_kw, dtype=float)
        if load_src.shape != (n,):
            raise ValueError(f"load_kw 需要 {n} 段，实际 {load_src.shape}")
        load = load_src * DT
    price = np.array([tariff_at(_step_time(day, t).hour)[1] for t in range(n)], dtype=float)

    cap = STATION["bess_capacity_kwh"]
    p_max = STATION["bess_power_kw"]
    eta = STATION["bess_eta"]
    e_step = p_max * DT                              # 单段最大电量
    soc0 = STATION["bess_soc_init"] * cap if soc_start_kwh is None else soc_start_kwh

    # 变量布局：imp | exp | ch | dis | soc(n+1) | peak
    i_imp, i_exp, i_ch, i_dis, i_soc = 0, n, 2 * n, 3 * n, 4 * n
    i_peak = 5 * n + 1
    nv = i_peak + 1

    c = np.zeros(nv)
    c[i_imp:i_imp + n] = price
    c[i_exp:i_exp + n] = -EXPORT_PRICE
    c[i_ch:i_ch + n] = THROUGHPUT_PENALTY
    c[i_dis:i_dis + n] = THROUGHPUT_PENALTY
    c[i_peak] = DEMAND_PRICE_DAY          # 需量电费，压住尖峰

    bounds = (
        [(0.0, TRANSFORMER_KW * DT)] * n +      # 购电受箱变容量限制
        [(0.0, float(pv[t])) for t in range(n)] +   # 上网只能来自当段光伏富余
        [(0.0, e_step)] * n +                   # 充电
        [(0.0, e_step)] * n +                   # 放电
        [(cap * STATION["bess_soc_min"], cap * STATION["bess_soc_max"])] * (n + 1) +
        [(0.0, TRANSFORMER_KW)]                 # 日最大需量
    )
    bounds = list(bounds)
    bounds[i_soc] = (soc0, soc0)                    # 日初固定
    bounds[i_soc + n] = (soc0, soc0)                # 日末闭合

    a_eq = lil_matrix((2 * n, nv), dtype=float)
    b_eq = np.zeros(2 * n)
    for t in range(n):
        # imp - exp + dis - ch = load - pv
        a_eq[t, i_imp + t] = 1.0
        a_eq[t, i_exp + t] = -1.0
        a_eq[t, i_dis + t] = 1.0
        a_eq[t, i_ch + t] = -1.0
        b_eq[t] = load[t] - pv[t]

        # -η·ch + dis/η - soc_t + soc_{t+1} = 0
        r = n + t
        a_eq[r, i_ch + t] = -eta
        a_eq[r, i_dis + t] = 1.0 / eta
        a_eq[r, i_soc + t] = -1.0
        a_eq[r, i_soc + t + 1] = 1.0

    # 需量约束：imp_t / Δt - peak ≤ 0
    a_ub = lil_matrix((n, nv), dtype=float)
    b_ub = np.zeros(n)
    for t in range(n):
        a_ub[t, i_imp + t] = 1.0 / DT
        a_ub[t, i_peak] = -1.0

    res = linprog(c, A_eq=a_eq.tocsr(), b_eq=b_eq, A_ub=a_ub.tocsr(), b_ub=b_ub,
                  bounds=bounds, method="highs", options={"time_limit": 60.0})
    if not res.success:
        raise RuntimeError(f"LP 求解失败：{res.status} {res.message}")

    x = res.x
    imp, exp = x[i_imp:i_imp + n], x[i_exp:i_exp + n]
    ch, dis = x[i_ch:i_ch + n], x[i_dis:i_dis + n]
    soc = x[i_soc:i_soc + n + 1]

    steps = []
    for t in range(n):
        ts = _step_time(day, t)
        steps.append({
            "t": t,
            "clock": ts.strftime("%H:%M"),
            "price": round(float(price[t]), 4),
            "load_kw": round(float(load[t] / DT), 1),
            "pv_kw": round(float(pv[t] / DT), 1),
            "grid_kw": round(float(imp[t] / DT), 1),
            "export_kw": round(float(exp[t] / DT), 1),
            "bess_kw": round(float((dis[t] - ch[t]) / DT), 2),   # 正=放电
            "soc": round(float(soc[t] / cap), 4),
        })

    cost = float(price @ imp - EXPORT_PRICE * exp.sum())
    peak_kw = float(x[i_peak])
    demand_yuan = peak_kw * DEMAND_PRICE_DAY
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "day": day.strftime("%Y-%m-%d"),
        "dt_hours": DT,
        "solver": {"status": int(res.status), "message": str(res.message),
                   "objective": round(cost + demand_yuan, 2)},
        "summary": {
            "energy_cost_yuan": round(cost, 2),
            "demand_charge_yuan": round(demand_yuan, 2),
            "total_cost_yuan": round(cost + demand_yuan, 2),
            "peak_kw": round(peak_kw, 1),
            "import_kwh": round(float(imp.sum()), 1),
            "export_kwh": round(float(exp.sum()), 1),
            "charge_kwh": round(float(ch.sum()), 1),
            "discharge_kwh": round(float(dis.sum()), 1),
        },
        "steps": steps,
    }


def write_plan(day: datetime | None = None) -> dict:
    day = day or datetime(2026, 11, 10, 0, 0)
    plan = build_day_ahead(day)
    PLAN_PATH.parent.mkdir(parents=True, exist_ok=True)
    PLAN_PATH.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def load_plan() -> dict | None:
    try:
        return json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


if __name__ == "__main__":
    p = write_plan()
    print(json.dumps(p["summary"], ensure_ascii=False, indent=2))
    print("solver:", p["solver"])
    print("written:", PLAN_PATH)
