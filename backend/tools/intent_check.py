"""Self-check for the optional parameter-intent guard and expiry-aware restore.

Run from backend:  python tools/intent_check.py
No live model or network is used.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["MAINTENANCE_WEBHOOK_URL"] = ""

from app.commands import CommandExecutor  # noqa: E402
from app.harness import AgentHarness, ModelReply, PolicyModel, ToolCall  # noqa: E402
from app.harness.intent import evaluate_parameter_intent  # noqa: E402
from app.kernel.simulator import Simulator  # noqa: E402
from app.kernel.store import EventStore  # noqa: E402
from app.tools import NotificationProvider, ToolRegistry, TwinTools  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


class FixedProposal:
    name = "scripted:intent-check"

    def __init__(self, kw: float) -> None:
        self.kw = kw

    async def chat(self, messages, tools):
        if any(m.get("role") == "tool" for m in messages):
            return ModelReply(text="done")
        return ModelReply(tool_calls=[ToolCall(id="p1", name="set_bess_power", args={"kw": self.kw, "duration_s": 300, "reason": "intent-check"})])


def evaluate_cases() -> None:
    exact = {"target": "BESS-01", "requested_power_kw": 260, "adjustment_policy": "exact"}
    d = evaluate_parameter_intent(exact, "set_bess_power", {"kw": 200})
    check("exact mismatch is rejected with intent_mismatch", not d.allowed and d.verdict == "intent_mismatch")
    d = evaluate_parameter_intent(exact, "set_bess_power", {"kw": 260})
    check("exact match passes", d.allowed and d.verdict == "exact_match")
    clamp = {"target": "BESS-01", "requested_power_kw": 260, "adjustment_policy": "allow_safe_clamp"}
    d = evaluate_parameter_intent(clamp, "set_bess_power", {"kw": 200})
    check("authorized clamp passes and is recorded", d.allowed and d.verdict == "authorized_adjustment" and d.authorized_adjustment)
    d = evaluate_parameter_intent(clamp, "set_bess_power", {"kw": 190})
    check("non-clamp deviation under clamp policy is rejected", not d.allowed and d.verdict == "unauthorized_adjustment")


async def harness_cases() -> None:
    for label, kw, intent, expected_state, expected_code in (
        ("guard rejects exact mismatch", 200, {"target": "BESS-01", "requested_power_kw": 260, "adjustment_policy": "exact"}, None, "intent_mismatch"),
        ("guard accepts authorized clamp", 200, {"target": "BESS-01", "requested_power_kw": 260, "adjustment_policy": "allow_safe_clamp"}, 200.0, None),
        ("no intent preserves numeric-only behaviour", 200, None, 200.0, None),
    ):
        store = EventStore(":memory:")
        sim = Simulator(store)
        sim.run_for(0.5)
        commands = CommandExecutor(sim)
        tools = ToolRegistry()
        TwinTools(sim, store, commands, NotificationProvider(sim)).register(tools)
        harness = AgentHarness(sim, store, tools, FixedProposal(kw), fallback=PolicyModel(sim),
                               trace_dir=Path(tempfile.gettempdir()) / "pvsc_intent_check")
        result = await harness.run("proposal", auto_approve=True, intent=intent)
        override = sim.snapshot()["bess"].get("override")
        actual = override["kw"] if override else None
        events = store.since(0, 100000)
        codes = [e.payload.get("code") for e in events if e.type == "agent.tool_call"]
        check(label + " (state)", actual == expected_state, str(actual))
        if expected_code:
            check(label + " (code/event)", expected_code in codes and any(e.type == "intent.evaluated" for e in events))
        elif intent:
            check(label + " (audit)", any(e.type == "intent.evaluated" for e in events)
                  and any(e.type == "command.verified" for e in events))
        check(label + " (session done)", result.get("status") == "done", str(result.get("status")))


async def main() -> None:
    print("Parameter-intent guard self-check")
    evaluate_cases()
    await harness_cases()
    check("all intent cases passed", not FAILS)
    if FAILS:
        print(f"RESULT: FAIL ({len(FAILS)})")
        raise SystemExit(1)
    print("RESULT: ALL PASS")


if __name__ == "__main__":
    asyncio.run(main())
