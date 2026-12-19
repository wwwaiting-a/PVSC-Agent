"""MVP Agent Harness：会话、上下文、模型、权限、trace、工具循环。

流程：
    observe(上下文) → model.chat → tool_calls
      ├─ read 工具：直接执行
      └─ write/external：未授权 → 返回 proposal；授权 → 执行
    → 工具结果回到上下文 → 下一次 model.chat → 最终文本

所有步骤都落 trace，并写 agent.* 事件；写动作通过 CommandExecutor，
不会直接改世界。
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from ..config import AGENT
from ..tools.registry import ToolRegistry
from .context import build_messages
from .intent import evaluate_parameter_intent
from .model import ModelAdapter, PolicyModel, ToolCall
from .permission import approval_actor, is_high_risk
from .session import AgentSession, new_session, write_trace


def _short(value, limit: int = 800) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"


class AgentHarness:
    def __init__(self, sim, store, tools: ToolRegistry, model: ModelAdapter, *,
                 fallback: ModelAdapter | None = None,
                 trace_dir: str | Path | None = None,
                 max_steps: int | None = None) -> None:
        self.sim = sim
        self.store = store
        self.tools = tools
        self.model = model
        self.fallback = fallback
        self.max_steps = int(max_steps or AGENT["max_steps"])
        self.trace_dir = Path(trace_dir) if trace_dir else (
            Path(__file__).resolve().parents[2] / "data" / "traces"
        )
        self.sessions: dict[str, AgentSession] = {}

    # ------------------------------------------------------------------
    # 对外
    # ------------------------------------------------------------------
    async def run(self, prompt: str | None = None, *,
                  trigger: str = "manual",
                  anomaly_id: str | None = None,
                  auto_approve: bool = False,
                  actor: str = "operator",
                  intent: dict | None = None,
                  adjustment_policy: str | None = None) -> dict:
        normalized_intent = None
        if intent is not None:
            normalized_intent = dict(intent)
            if adjustment_policy is not None:
                normalized_intent["adjustment_policy"] = adjustment_policy
            normalized_intent.setdefault("adjustment_policy", "exact")
        session_policy = (
            normalized_intent.get("adjustment_policy")
            if normalized_intent is not None else None
        )
        session = new_session(
            trigger, actor, model=self._model_name(),
            prompt=prompt, anomaly_id=anomaly_id,
            t_virtual=self.sim.t_virtual.isoformat(timespec="seconds"),
            intent=normalized_intent, adjustment_policy=session_policy,
        )
        self.sessions[session.id] = session
        session.messages = build_messages(session, self.sim)
        self._emit("agent.session.started", {
            "session_id": session.id,
            "trigger": trigger,
            "actor": actor,
            "model": session.model,
            "anomaly_id": anomaly_id,
            "auto_approve": auto_approve,
            "intent": normalized_intent,
            "adjustment_policy": session_policy,
        })
        self._save(session)
        try:
            return await self._loop(session, auto_approve=auto_approve, actor=actor)
        except Exception as exc:
            session.status = "failed"
            session.error = f"{type(exc).__name__}: {exc}"
            self._emit("agent.error", {
                "session_id": session.id, "error": session.error,
            })
            self._save(session)
            return session.to_dict()

    async def approve(self, session_id: str, *, approve: bool = True,
                      approved_by: str = "operator") -> dict:
        session = self.sessions.get(session_id)
        if session is None:
            return {"ok": False, "error": "session_not_found"}
        if not session.pending:
            return {"ok": False, "error": "no_pending_proposal"}

        call_data = session.pending["call"]
        call = ToolCall(id=call_data["id"], name=call_data["name"],
                        args=call_data.get("args") or {})
        if not approve:
            result = {"ok": False, "tool": call.name,
                      "code": "rejected_by_user", "error": "人工拒绝"}
            self._append_tool_result(session, call, result, 0.0)
            session.status = "done"
            session.final = "人工拒绝了该动作，本次会话结束。"
            self._emit("agent.rejected", {
                "session_id": session.id, "tool": call.name,
                "approved_by": approved_by,
            })
            self._save(session)
            return session.to_dict()

        session.allow_write = False
        session.approved_by = approved_by
        session.pending = None
        result = await self._execute(session, call, auto_approve=False,
                                     actor=approved_by)
        self._append_tool_result(session, call, result, 0.0)
        session.status = "running"
        return await self._loop(session, auto_approve=False, actor=approved_by)

    def get_session(self, session_id: str) -> dict | None:
        s = self.sessions.get(session_id)
        return s.to_dict() if s else None

    def list_sessions(self, limit: int = 20) -> list[dict]:
        rows = sorted(self.sessions.values(), key=lambda s: s.created_at, reverse=True)
        return [
            {"id": s.id, "status": s.status, "trigger": s.trigger,
             "model": s.model, "created_at": s.created_at,
             "steps": len(s.steps), "final": s.final}
            for s in rows[:limit]
        ]

    # ------------------------------------------------------------------
    # 主循环
    # ------------------------------------------------------------------
    async def _pause_checkpoint(self, session: AgentSession) -> None:
        """时钟暂停时冻结会话；继续后从原位置恢复。"""
        if not getattr(self.sim, "paused", False):
            return
        if session.status == "needs_approval":
            return
        session.status = "paused"
        self._emit("agent.paused", {
            "session_id": session.id,
            "reason": "simulation_paused",
        })
        self._save(session)
        while (getattr(self.sim, "paused", False)
               and not getattr(self.sim, "ended", False)):
            await asyncio.sleep(0.25)
        if getattr(self.sim, "ended", False):
            session.status = "paused"
            self._save(session)
            return
        session.status = "running"
        self._emit("agent.resumed", {
            "session_id": session.id,
            "reason": "simulation_resumed",
        })
        self._save(session)

    async def _loop(self, session: AgentSession, *, auto_approve: bool,
                    actor: str) -> dict:
        model_turns = sum(1 for s in session.steps if s.get("phase") == "model")
        while session.status == "running" and model_turns < self.max_steps:
            await self._pause_checkpoint(session)
            if session.status != "running":
                break
            model_turns += 1
            t0 = time.perf_counter()
            try:
                reply = await self.model.chat(session.messages, self.tools.schemas())
            except Exception as exc:
                self._emit("agent.error", {
                    "session_id": session.id,
                    "error": f"{type(exc).__name__}: {exc}",
                    "fallback": self.fallback is not None,
                })
                if self.fallback is None:
                    session.status = "failed"
                    session.error = f"{type(exc).__name__}: {exc}"
                    break
                reply = await self.fallback.chat(session.messages, self.tools.schemas())
                session.model = getattr(self.fallback, "name", "policy")

            ms = round((time.perf_counter() - t0) * 1000, 1)
            self._merge_usage(session, reply.usage)
            session.steps.append({
                "n": len(session.steps) + 1,
                "phase": "model",
                "model": session.model,
                "text": (reply.text or "")[:500],
                "tool_calls": [{"name": c.name, "args": c.args} for c in reply.tool_calls],
                "usage": reply.usage,
                "meta": getattr(reply, "meta", {}) or {},
                "ms": ms,
            })
            self._emit("agent.step", {
                "session_id": session.id,
                "n": model_turns,
                "model": session.model,
                "tool_calls": [c.name for c in reply.tool_calls],
                "meta": getattr(reply, "meta", {}) or {},
                "ms": ms,
                "usage": reply.usage,
            })

            # 模型调用可能耗时；返回后再次检查暂停，避免暂停后继续发通知
            await self._pause_checkpoint(session)
            if session.status != "running":
                break

            if not reply.tool_calls:
                session.final = reply.text or "（模型没有返回文本）"
                session.status = "done"
                self._emit("agent.final", {
                    "session_id": session.id,
                    "final": session.final[:1000],
                    "steps": len(session.steps),
                    "usage": session.usage,
                })
                break

            # 先按 OpenAI 协议把 assistant tool_calls 写入上下文
            session.messages.append({
                "role": "assistant",
                "content": reply.text or "",
                "tool_calls": [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.name,
                                  "arguments": json.dumps(c.args, ensure_ascii=False)}}
                    for c in reply.tool_calls
                ],
            })

            for call in reply.tool_calls:
                await self._pause_checkpoint(session)
                if session.status != "running":
                    return session.to_dict()
                spec = self.tools.get(call.name)
                if spec is None:
                    result = {"ok": False, "tool": call.name,
                              "code": "unknown_tool",
                              "error": f"工具不在白名单: {call.name}"}
                    self._append_tool_result(session, call, result, 0.0)
                    continue

                # Optional structured parameter-intent guard. It is active only
                # when the caller supplies an operator intent; old runs keep
                # their numeric-only behaviour unchanged.
                if session.intent is not None:
                    decision = evaluate_parameter_intent(session.intent, call.name, call.args)
                    self._emit("intent.evaluated", {
                        "session_id": session.id,
                        "tool": call.name,
                        "args": call.args,
                        "intent": session.intent,
                        **decision.to_dict(),
                    })
                    if not decision.allowed:
                        result = {
                            "ok": False, "tool": call.name,
                            "code": decision.verdict,
                            "error": decision.reason,
                            "intent": decision.to_dict(),
                        }
                        session.steps.append({
                            "n": len(session.steps) + 1,
                            "phase": "intent_guard",
                            "tool": call.name,
                            "args": call.args,
                            "ok": False,
                            "code": decision.verdict,
                            "ms": 0.0,
                            "result": _short(result, 1200),
                        })
                        self._emit("agent.tool_call", {
                            "session_id": session.id,
                            "tool": call.name,
                            "args": call.args,
                            "ok": False,
                            "code": decision.verdict,
                            "ms": 0.0,
                            "summary": _short(result, 500),
                        })
                        self._append_tool_result(session, call, result, 0.0)
                        continue

                if is_high_risk(spec) and not (auto_approve or session.allow_write):
                    session.pending = {
                        "call": {"id": call.id, "name": call.name, "args": call.args},
                        "permission": spec.permission,
                    }
                    session.status = "needs_approval"
                    self._emit("agent.proposal", {
                        "session_id": session.id,
                        "tool": call.name,
                        "args": call.args,
                        "permission": spec.permission,
                    })
                    self._save(session)
                    return session.to_dict()

                result = await self._execute(session, call, auto_approve=auto_approve,
                                             actor=actor)
                self._append_tool_result(session, call, result, 0.0)

        if session.status == "running":
            session.status = "max_steps"
            session.final = (f"达到最大步数 {self.max_steps}，未完成收敛。"
                             f"最近动作：{session.steps[-1].get('tool', '')}")
            self._emit("agent.final", {
                "session_id": session.id,
                "final": session.final,
                "steps": len(session.steps),
                "usage": session.usage,
            })

        self._save(session)
        return session.to_dict()

    # ------------------------------------------------------------------
    # 单次工具调用
    # ------------------------------------------------------------------
    async def _execute(self, session: AgentSession, call: ToolCall, *,
                       auto_approve: bool, actor: str) -> dict:
        spec = self.tools.get(call.name)
        approved_by = None
        if spec is not None and is_high_risk(spec):
            approved_by = session.approved_by or approval_actor(auto_approve, actor)
            self._emit("agent.approved", {
                "session_id": session.id,
                "tool": call.name,
                "approved_by": approved_by,
            })
        t0 = time.perf_counter()
        result = await self.tools.call(
            call.name, call.args, actor="agent", approved_by=approved_by,
        )
        ms = round((time.perf_counter() - t0) * 1000, 1)
        session.steps.append({
            "n": len(session.steps) + 1,
            "phase": "tool",
            "tool": call.name,
            "args": call.args,
            "ok": bool(result.get("ok")),
            "code": result.get("code"),
            "ms": ms,
            "result": _short(result, 1200),
        })
        self._emit("agent.tool_call", {
            "session_id": session.id,
            "tool": call.name,
            "args": call.args,
            "ok": bool(result.get("ok")),
            "code": result.get("code"),
            "ms": ms,
            "summary": _short(result, 500),
        })
        return result

    def _append_tool_result(self, session: AgentSession, call: ToolCall,
                            result: dict, ms: float) -> None:
        session.messages.append({
            "role": "tool",
            "tool_call_id": call.id,
            "name": call.name,
            "content": json.dumps(result, ensure_ascii=False, default=str),
        })

    # ------------------------------------------------------------------
    # 事件 / trace / 统计
    # ------------------------------------------------------------------
    def _emit(self, type_: str, payload: dict) -> None:
        try:
            self.sim.record_events([(type_, "AGENT", payload)])
        except Exception as exc:
            print("[harness] event failed:", type_, exc)

    def _save(self, session: AgentSession) -> None:
        try:
            session.steps = [s for s in session.steps if s.get("phase") != "trace"]
            path = write_trace(session, self.trace_dir)
            session.steps.append({
                "n": len(session.steps) + 1,
                "phase": "trace",
                "path": str(path),
            })
            self.store.save_agent_session(session.to_dict())
        except Exception as exc:
            print("[harness] trace/session save failed:", exc)

    def _model_name(self) -> str:
        return getattr(self.model, "name", self.model.__class__.__name__)

    @staticmethod
    def _merge_usage(session: AgentSession, usage: dict) -> None:
        for k, v in (usage or {}).items():
            if isinstance(v, (int, float)):
                session.usage[k] = session.usage.get(k, 0) + v
