"""上下文装配：系统提示 + 当前状态摘要 + 触发消息。

不是把整份快照塞给模型，而是给"做决策需要的摘要"：
站级功率、储能、充电负荷、排队、当前异常、最近命令/事件。
细节由模型自己调 read_series / list_events / read_anomalies 获取。
"""

from __future__ import annotations

import json

SYSTEM_PROMPT = """你是光储充一体化电站的数字孪生运行 Agent。

职责：
1. 先读当前状态，再判断是否需要动作；不要凭猜测下发命令。
2. 异常处置优先级：人身/设备安全 > 关口需量 > 经济性 > 用户体验。
3. 写操作只能通过工具：set_bess_power / set_charger_limit / clear_bess_override。
4. 外部动作只能通过工具：notify_maintenance。
5. 高风险动作（储能功率、桩限功率、通知运维）必须说明理由，等待授权。
6. 结论必须引用工具返回的数据；不要编造数字。
7. 如果信息不足，先调用 read_state / read_series / list_events / read_anomalies。
8. 写/外部工具如果被权限门拦下，会返回 approval_required；在收到这个结果之前，按预案直接调用工具，不要只给建议。
9. `bess.over_temp`（critical）的标准处置顺序：notify_maintenance(critical) → set_bess_power(kw=0, duration_s=600) → read_anomalies。若异常仍 active，说明已通知运维、建议人工到场，不要重复刷消息。

工具调用后，用中文给出一段简短处置说明：做了什么、为什么、预期效果、风险。"""


def compact_state(sim) -> dict:
    s = sim.snapshot()
    return {
        "t_virtual": s["t_virtual"],
        "tariff": s["tariff"],
        "pv": {"p": s["pv"]["p"], "irradiance": s["pv"]["irradiance"]},
        "bess": {
            "soc": s["bess"]["soc"], "p": s["bess"]["p"],
            "state": s["bess"]["state"], "t_cell": s["bess"]["t_cell"],
            "override": s["bess"]["override"],
        },
        "ev": {"p": s["ev"]["p"], "active": s["ev"]["active"],
               "queue": s["ev"]["queue"]},
        "station": {
            "p_grid": s["station"]["p_grid"],
            "load_rate": s["station"]["load_rate"],
            "peak_demand": s["station"]["peak_demand"],
            "cost_today": s["station"]["cost_today"],
        },
        "anomalies": s["anomalies"],
        "detections": s.get("detections", []),
        "chargers": [
            {"id": c["id"], "state": c["state"], "p": c["p"],
             "limit_kw": c["limit_kw"]}
            for c in s["chargers"]
        ],
    }


def build_messages(session, sim) -> list[dict]:
    state = compact_state(sim)
    system = (
        SYSTEM_PROMPT
        + "\n\n当前状态（JSON）：\n"
        + json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    )
    if session.trigger == "anomaly":
        snap = sim.snapshot()
        pools = [
            snap.get("detections") or [],
            snap.get("anomalies") or [],
        ]
        anomaly = next(
            (a for pool in pools for a in pool
             if a.get("id") == session.anomaly_id),
            None,
        )
        body = (
            f"异常触发：{json.dumps(anomaly, ensure_ascii=False) if anomaly else '未知异常'}\n"
            "请判断是否需要通知维修、调整储能或限制充电桩，并按工具流程执行。"
        )
    else:
        body = session.prompt or "请巡检当前运行状态，发现风险时给出处置建议。"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": body},
    ]
