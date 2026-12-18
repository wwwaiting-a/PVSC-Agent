"""命令 / 工具 / Harness 自检。

用法：
    cd backend
    python tools/agent_check.py

不依赖 pytest；失败打印 FAIL 并以非零码退出。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 自检不向真实通知通道发消息
os.environ["DINGTALK_WEBHOOK"] = ""
os.environ["DINGTALK_SECRET"] = ""
os.environ["MAINTENANCE_WEBHOOK_URL"] = ""

from app.commands import Command, CommandExecutor  # noqa: E402
from app.harness import (AgentHarness, DeepSeekAdapter, ModelReply,  # noqa: E402
                         PolicyModel, ToolCall)
from app.kernel.anomalies import Anomaly  # noqa: E402
from app.kernel.simulator import Simulator  # noqa: E402
from app.kernel.store import EventStore  # noqa: E402
from app.tools import NotificationProvider, ToolRegistry, TwinTools  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(f"{name}: {detail}")


class ScriptedModel:
    name = "scripted:test"

    def __init__(self) -> None:
        self.calls = 0

    async def chat(self, messages, tools):
        self.calls += 1
        if messages and messages[-1].get("role") == "tool":
            return ModelReply(text="已按授权执行。")
        return ModelReply(
            text="需要限制 DC-01 的功率。",
            tool_calls=[ToolCall(id="c1", name="set_charger_limit",
                                 args={"charger_id": "DC-01", "kw": 60,
                                       "reason": "test"})],
        )


class FaultyReadbackExecutor(CommandExecutor):
    """只扰动回读观测，让补偿分支在离线自检中真实可触发。"""

    def __init__(self, sim, *, action: str) -> None:
        super().__init__(sim)
        self.faulty_action = action

    def _apply(self, cmd: Command):
        old, intended, observed = super()._apply(cmd)
        if cmd.action == self.faulty_action:
            observed = dict(observed)
            if cmd.action == "set_bess_power":
                observed["kw"] = float(observed["kw"]) + 1.0
            elif cmd.action == "clear_bess_override":
                observed["kw"] = 0.0
        return old, intended, observed


def build():
    store = EventStore(":memory:")
    sim = Simulator(store)
    sim.run_for(0.5)
    commands = CommandExecutor(sim)
    provider = NotificationProvider(sim)
    tools = ToolRegistry()
    TwinTools(sim, store, commands, provider).register(tools)
    return store, sim, commands, provider, tools


async def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print("=" * 64)
    print("PVSC-Agent commands / tools / harness check")
    print("=" * 64)

    store, sim, commands, provider, tools = build()

    print("\n[1] 命令校验与回读")
    r = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                 params={"kw": 50, "duration_s": 300},
                                 actor="operator", reason="test"))
    check("合法储能命令通过", r.ok, r.message or "")
    check("回读 override=50", (r.observed or {}).get("kw") == 50, str(r.observed))
    check("命令事件 4 条", len(r.events) == 4, str(r.events))

    r_key = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                     params={"kw": 50, "duration_s": 300},
                                     actor="operator", reason="test",
                                     idempotency_key="k1"))
    check("幂等命令首次成功", r_key.ok and not r_key.cached)
    r_cached = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                        params={"kw": 50, "duration_s": 300},
                                        actor="operator", reason="test",
                                        idempotency_key="k1"))
    check("同键同参返回 cached", r_cached.cached and r_cached.ok, str(r_cached))
    r_conflict = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                          params={"kw": 40, "duration_s": 300},
                                          actor="operator", reason="test",
                                          idempotency_key="k1"))
    check("同键不同参被拒绝", not r_conflict.ok and r_conflict.code == "idempotency_conflict",
          str(r_conflict.code))

    r_bad = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                     params={"kw": 999, "duration_s": 300},
                                     actor="operator"))
    check("超功率被拒绝", not r_bad.ok and r_bad.code == "power_limit", r_bad.code or "")

    r_agent = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                       params={"kw": 10, "duration_s": 300},
                                       actor="agent"))
    check("Agent 未授权被拒绝", not r_agent.ok and r_agent.code == "approval_required",
          r_agent.code or "")

    r_limit = commands.execute(Command(action="set_charger_limit", target="DC-01",
                                       params={"kw": 60}, actor="operator",
                                       reason="test"))
    check("桩限功率通过", r_limit.ok, r_limit.message or "")
    check("回读桩限功率=60", (r_limit.observed or {}).get("kw") == 60, str(r_limit.observed))
    r_limit_bad = commands.execute(Command(action="set_charger_limit", target="DC-01",
                                           params={"kw": 200}, actor="operator"))
    check("桩超额定被拒绝", not r_limit_bad.ok and r_limit_bad.code == "power_limit")

    r_clear = commands.execute(Command(action="clear_bess_override", target="BESS-01",
                                       params={}, actor="operator"))
    check("清除储能覆盖通过", r_clear.ok)
    check("清除后 override 为空", (sim.snapshot()["bess"].get("override")) is None)

    r_exp = commands.execute(Command(action="set_bess_power", target="BESS-01",
                                     params={"kw": 20, "duration_s": 60},
                                     actor="operator", reason="expiry test"))
    check("短时覆盖下发成功", r_exp.ok)
    sim.run_for(61 / 3600.0)
    check("覆盖到期后自动清除",
          sim.snapshot()["bess"].get("override") is None)
    check("覆盖到期事件已落库",
          any(e.type == "bess.override_cleared" for e in store.since(0, 10000)))

    print("\n[1b] BESS 回读失败后的精确补偿")
    store_b, sim_b, commands_b, _, _ = build()
    seeded = commands_b.execute(Command(
        action="set_bess_power", target="BESS-01",
        params={"kw": 40, "duration_s": 1200},
        actor="operator", reason="old override",
    ))
    check("旧覆盖作为补偿基线", seeded.ok)
    old_override = sim_b.snapshot()["bess"]["override"]
    sim_b.run_for(60 / 3600.0)

    faulty_set = FaultyReadbackExecutor(sim_b, action="set_bess_power")
    failed_set = faulty_set.execute(Command(
        action="set_bess_power", target="BESS-01",
        params={"kw": 80, "duration_s": 600},
        actor="operator", reason="faulty set probe",
    ))
    restored = sim_b.snapshot()["bess"]["override"]
    check("BESS 新设定回读不一致会走 verify_failed",
          not failed_set.ok and failed_set.code == "verify_failed",
          str(failed_set.code))
    check("补偿恢复旧功率值 40 kW",
          restored is not None and restored["kw"] == 40.0, str(restored))
    check("补偿保留原绝对到期时间",
          restored is not None and restored["until"] == old_override["until"],
          f"{restored and restored.get('until')} vs {old_override['until']}")
    check("补偿恢复原归属元数据",
          restored is not None
          and restored["by"] == old_override["by"]
          and restored["reason"] == old_override["reason"],
          str(restored))

    before_clear = sim_b.snapshot()["bess"]["override"]
    sim_b.run_for(30 / 3600.0)
    faulty_clear = FaultyReadbackExecutor(sim_b, action="clear_bess_override")
    failed_clear = faulty_clear.execute(Command(
        action="clear_bess_override", target="BESS-01", params={},
        actor="operator", reason="faulty clear probe",
    ))
    after_clear = sim_b.snapshot()["bess"]["override"]
    check("BESS 清除回读不一致会走 verify_failed",
          not failed_clear.ok and failed_clear.code == "verify_failed",
          str(failed_clear.code))
    check("清除失败后恢复旧覆盖的完整快照",
          after_clear == before_clear,
          f"{after_clear} vs {before_clear}")
    store_b.close()

    print("\n[2] 工具权限与外部动作")
    denied = await tools.call("set_charger_limit",
                              {"charger_id": "DC-01", "kw": 50, "reason": "x"},
                              actor="agent")
    check("工具层拒绝未授权写", not denied["ok"] and denied["code"] == "approval_required",
          str(denied))

    allowed = await tools.call("set_charger_limit",
                               {"charger_id": "DC-01", "kw": 50, "reason": "x"},
                               actor="agent", approved_by="operator")
    check("工具层放行已授权写", allowed["ok"] and allowed["data"]["ok"], str(allowed))

    notice = await tools.call("notify_maintenance",
                              {"severity": "warning", "title": "测试工单",
                               "detail": "单桩通信异常", "device": "DC-01"},
                              actor="agent", approved_by="operator")
    check("维修通知成功", notice["ok"] and notice["data"]["simulated"], str(notice))
    check("维修工单号非空", bool(notice["data"]["ticket_id"]), str(notice["data"]))

    events = store.since(0, 10000)
    notification_events = [e for e in events if e.type == "notification.sent"]
    check("notification.sent 已落库", len(notification_events) >= 1,
          f"count={len(notification_events)}")
    check("command.* 事件已落库",
          any(e.type == "command.verified" for e in events))

    print("\n[3] 权限门与人工授权")
    scripted = ScriptedModel()
    harness = AgentHarness(sim, store, tools, scripted,
                           fallback=PolicyModel(sim),
                           trace_dir=Path(tempfile.gettempdir()) / "pvsc_traces_test")
    pending = await harness.run("限制 DC-01", auto_approve=False)
    check("未授权会话停在 needs_approval", pending["status"] == "needs_approval",
          pending["status"])
    check("未授权时未执行写工具",
          not any(s.get("phase") == "tool" and s.get("tool") == "set_charger_limit"
                  for s in pending["steps"]))
    approved = await harness.approve(pending["id"], approve=True, approved_by="tester")
    check("授权后会话完成", approved["status"] == "done", approved["status"])
    check("授权后桩限功率已生效",
          sim.snapshot()["chargers"][0]["limit_kw"] == 60,
          str(sim.snapshot()["chargers"][0]["limit_kw"]))

    print("\n[4] 异常处置（PolicyModel + 自动授权）")
    now = sim.t_virtual
    anomaly = Anomaly(
        id="anom_test01", kind="bess.over_temp", subject="BESS-01",
        severity="critical", detail="电芯温度超过 40℃",
        raised_at=now, until=now + timedelta(minutes=10), duration_s=600,
    )
    sim.anomalies.active.append(anomaly)
    h2 = AgentHarness(sim, store, tools, PolicyModel(sim),
                      fallback=PolicyModel(sim),
                      trace_dir=Path(tempfile.gettempdir()) / "pvsc_traces_test")
    result = await h2.run(trigger="anomaly", anomaly_id="anom_test01",
                          auto_approve=True)
    tools_used = [s.get("tool") for s in result["steps"] if s.get("phase") == "tool"]
    check("异常会话完成", result["status"] == "done", result["status"])
    check("发出维修通知", "notify_maintenance" in tools_used, str(tools_used))
    check("复查异常状态", "read_anomalies" in tools_used, str(tools_used))
    check("下发储能保险动作", "set_bess_power" in tools_used, str(tools_used))
    check("最终文本非空", bool(result.get("final")), str(result.get("final"))[:80])

    trace_file = Path(tempfile.gettempdir()) / "pvsc_traces_test" / f"{result['id']}.json"
    check("trace 文件已落盘", trace_file.exists(), str(trace_file))
    if trace_file.exists():
        trace = json.loads(trace_file.read_text(encoding="utf-8"))
        check("trace 包含工具步骤",
              any(s.get("phase") == "tool" for s in trace.get("steps", [])))
        check("trace 包含 usage", "usage" in trace)

    print("\n[5] 指标与读取工具")
    metrics = await tools.call("get_metrics", {}, actor="agent")
    check("get_metrics 成功", metrics["ok"])
    check("完成率字段存在", "completion_rate" in metrics["data"], str(metrics["data"]))
    state = await tools.call("read_state", {}, actor="agent")
    check("read_state 成功", state["ok"] and "bess" in state["data"])
    series = await tools.call("read_series", {"metrics": ["p_pv", "p_ev"], "limit": 10},
                              actor="agent")
    check("read_series 成功", series["ok"] and len(series["data"]["series"]) == 2)
    evs = await tools.call("list_events", {"limit": 5, "type_prefix": "command."},
                           actor="agent")
    check("list_events 过滤成功", evs["ok"] and all(
        e["type"].startswith("command.") for e in evs["data"]["events"]))
    plan = await tools.call("solve_plan", {}, actor="agent")
    check("solve_plan 成功", plan["ok"] and "summary" in plan["data"], str(plan)[:160])
    check("solve_plan 返回 96 段的小时抽样",
          plan["ok"] and len(plan["data"]["hourly"]) == 24)

    print("\n[6] LLM 不可用时的兜底")
    h3 = AgentHarness(sim, store, tools, DeepSeekAdapter(api_key=""),
                      fallback=PolicyModel(sim),
                      trace_dir=Path(tempfile.gettempdir()) / "pvsc_traces_test")
    out = await h3.run("请巡检当前状态", auto_approve=True)
    check("无 key 时自动退回 PolicyModel", out["status"] == "done", out["status"])
    check("会话模型标为 policy", out["model"] == "policy:offline", out["model"])
    check("仍产出最终文本", bool(out.get("final")), str(out.get("final"))[:80])

    print("\n" + "-" * 64)
    if FAILS:
        print(f"RESULT: FAIL ({len(FAILS)})")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("RESULT: ALL PASS")
    store.close()


if __name__ == "__main__":
    asyncio.run(main())
