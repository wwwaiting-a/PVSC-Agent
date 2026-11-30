"""模型适配：DeepSeek（OpenAI 兼容） + 离线 PolicyModel。

MVP 的原则：
* 有 DEEPSEEK_API_KEY 就用真实模型；
* 没有 key 或调用失败，就退回确定性 PolicyModel；
* 两者都只输出"文本 + 工具调用"，不直接改世界。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from ..config import AGENT, JEV
from .jev import JevClient, JevDecision, JevError


class ModelError(RuntimeError):
    pass


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass(slots=True)
class ModelReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)


class ModelAdapter(Protocol):
    name: str

    async def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...


class DeepSeekAdapter:
    """DeepSeek / OpenAI 兼容的 chat completions。"""

    def __init__(self, *, api_key: str | None = None,
                 base_url: str | None = None,
                 model: str | None = None,
                 timeout: float = 60.0) -> None:
        # None = 读环境变量；空字符串 = 显式禁用（测试/离线兜底用）
        if api_key is None:
            self.api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        else:
            self.api_key = api_key.strip()
        self.base_url = (base_url or os.getenv("DEEPSEEK_BASE_URL", "")
                         or str(AGENT["base_url"])).rstrip("/")
        self.model = model or os.getenv("DEEPSEEK_MODEL", str(AGENT["model"]))
        self.timeout = timeout
        self.name = f"deepseek:{self.model}"

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        if not self.api_key:
            raise ModelError("缺少 DEEPSEEK_API_KEY")
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": float(AGENT["temperature"]),
            "max_tokens": int(AGENT["max_tokens"]),
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, json=payload, headers=headers)
        except Exception as exc:
            raise ModelError(f"请求失败: {type(exc).__name__}: {exc}") from exc

        if resp.status_code >= 400:
            raise ModelError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            data = resp.json()
            msg = data["choices"][0]["message"]
        except Exception as exc:
            raise ModelError(f"响应格式异常: {exc}") from exc

        calls: list[ToolCall] = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                args = {}
            calls.append(ToolCall(
                id=c.get("id") or f"call_{i}",
                name=str(fn.get("name") or ""),
                args=args,
            ))
        return ModelReply(
            text=msg.get("content") or "",
            tool_calls=calls,
            usage=data.get("usage") or {},
        )


class PolicyModel:
    """离线兜底：按当前状态选动作，行为可复现。

    Jev 可用时，先让 Jev 在少数策略里做一次有界选择；Jev 不可用、
    超时、返回未知策略或置信度不足时，完全退回下面的固定策略。
    """

    name = "policy:offline"
    JEV_STRATEGIES = {
        "bess.over_temp": ["derate_bess", "notify_only", "monitor"],
        "charger.fault": ["notify_only", "monitor"],
        "grid.overload": ["shave_peak", "notify_only", "monitor"],
        "pv.cloud_drop": ["notify_only", "monitor"],
    }

    def __init__(self, sim, jev: JevClient | None = None) -> None:
        self.sim = sim
        self.jev = jev
        self._seq = 0
        self._jev_cache: dict[str, tuple[JevDecision | None, str]] = {}

    async def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        used = {m.get("name") for m in messages if m.get("role") == "tool"}
        snap = self.sim.snapshot()
        active = (snap.get("detections") or []) + (snap.get("anomalies") or [])
        critical = next((a for a in active if a.get("severity") == "critical"), None)
        warning = next((a for a in active if a.get("severity") == "warning"), None)
        anomaly = critical or warning

        if not anomaly:
            if "read_state" not in used:
                return self._reply([("read_state", {})])
            return self._final(used)

        kind = anomaly.get("kind")
        subject = anomaly.get("subject", "ST-01")
        detail = anomaly.get("detail", "")

        decision, jev_reason = await self._jev_decide(snap, anomaly, kind, subject)
        meta = {"decision": "policy", "reason": jev_reason}
        if decision is not None:
            meta = {"decision": "jev", **decision.to_dict()}

        if kind == "bess.over_temp":
            notify = ("notify_maintenance", {
                "severity": "critical", "title": "储能电芯过温",
                "detail": detail, "device": subject,
                "anomaly_id": anomaly.get("id"),
            })
            default = [
                notify,
                ("set_bess_power", {
                    "kw": 0, "duration_s": 600,
                    "reason": "over-temp fail-safe",
                }),
                ("read_anomalies", {}),
            ]
            steps = self._strategy_steps(decision, default, notify)
        elif kind == "charger.fault":
            notify = ("notify_maintenance", {
                "severity": "warning", "title": f"{subject} 充电桩故障",
                "detail": detail, "device": subject,
                "anomaly_id": anomaly.get("id"),
            })
            default = [notify]
            steps = self._strategy_steps(decision, default, notify)
        elif kind == "grid.overload":
            notify = ("notify_maintenance", {
                "severity": "warning", "title": "关口需量越限风险",
                "detail": detail, "device": subject,
                "anomaly_id": anomaly.get("id"),
            })
            default = [
                ("set_bess_power", {
                    "kw": 80 if snap["bess"]["soc"] > 0.2 else 0,
                    "duration_s": 600,
                    "reason": "peak shaving under grid overload",
                }),
                notify,
            ]
            steps = self._strategy_steps(decision, default, notify)
        else:
            notify = ("notify_maintenance", {
                "severity": "warning", "title": f"{kind} 异常",
                "detail": detail, "device": subject,
                "anomaly_id": anomaly.get("id"),
            })
            default = [("read_state", {})]
            steps = self._strategy_steps(decision, default, notify)

        # 一次只返回一个动作：写/外部动作可以逐个审批，不会"批准一个带出全部"
        for name, args in steps:
            if name not in used:
                return self._reply([(name, args)], meta=meta)

        # 本地处置后复查：异常仍在，交由人工/运维跟进（不再拨打电话）
        if (kind == "bess.over_temp" and "read_anomalies" in used):
            still = any(
                a.get("kind") == "bess.over_temp"
                for a in (snap.get("anomalies") or [])
            )
            if still:
                return ModelReply(
                    text=(f"储能过温仍未恢复（{subject}）。已通知运维，"
                          "建议人工到场处理并持续观察电芯温度。"),
                    usage={"prompt_tokens": 0, "completion_tokens": 0},
                    meta=meta,
                )

        return self._final(used, meta=meta)

    def _strategy_steps(self, decision: JevDecision | None,
                        default: list[tuple[str, dict]],
                        notify: tuple[str, dict]) -> list[tuple[str, dict]]:
        if decision is None:
            return default
        # Jev 认为需要人工时，只做通知，不自动执行写操作。
        if decision.needs_human:
            return [notify]
        if decision.strategy == "notify_only":
            return [notify]
        if decision.strategy == "monitor":
            return [("read_anomalies", {})]
        return default

    async def _jev_decide(self, snap: dict, anomaly: dict, kind: str,
                          subject: str) -> tuple[JevDecision | None, str]:
        if self.jev is None or not self.jev.available:
            return None, "disabled"
        strategies = self.JEV_STRATEGIES.get(kind)
        if not strategies:
            return None, "unsupported_kind"
        key = str(anomaly.get("id") or f"{kind}:{subject}")
        cached = self._jev_cache.get(key)
        if cached is not None:
            return cached
        state = self._jev_state(snap, anomaly)
        try:
            decision = await self.jev.decide(state, kind=kind, strategies=strategies)
        except Exception as exc:
            reason = f"error:{type(exc).__name__}"
            if len(self._jev_cache) > 64:
                self._jev_cache.clear()
            self._jev_cache[key] = (None, reason)
            return None, reason
        if decision.confidence < float(JEV["min_confidence"]):
            result = (None, f"low_confidence:{decision.confidence:.2f}")
        elif decision.needs_human:
            result = (decision, "ok_needs_human")
        else:
            result = (decision, "ok")
        if len(self._jev_cache) > 64:
            self._jev_cache.clear()
        self._jev_cache[key] = result
        return result

    @staticmethod
    def _jev_state(snap: dict, anomaly: dict) -> str:
        data = {
            "t_virtual": snap.get("t_virtual"),
            "anomaly": {
                "id": anomaly.get("id"),
                "kind": anomaly.get("kind"),
                "subject": anomaly.get("subject"),
                "severity": anomaly.get("severity"),
                "detail": anomaly.get("detail"),
            },
            "station": {
                "load_rate": (snap.get("station") or {}).get("load_rate"),
                "p_grid": (snap.get("station") or {}).get("p_grid"),
                "pv_p": (snap.get("pv") or {}).get("p"),
            },
            "bess": {
                "soc": (snap.get("bess") or {}).get("soc"),
                "p": (snap.get("bess") or {}).get("p"),
                "t_cell": (snap.get("bess") or {}).get("t_cell"),
            },
            "ev": {
                "queue": (snap.get("ev") or {}).get("queue"),
                "active": (snap.get("ev") or {}).get("active"),
            },
        }
        return json.dumps(data, ensure_ascii=False)

    def _reply(self, calls: list[tuple[str, dict]],
               meta: dict | None = None) -> ModelReply:
        out = []
        for name, args in calls:
            self._seq += 1
            out.append(ToolCall(id=f"policy_{self._seq}", name=name, args=args))
        return ModelReply(text="", tool_calls=out, meta=meta or {})

    @staticmethod
    def _final(used: set[str | None], meta: dict | None = None) -> ModelReply:
        names = [n for n in ("notify_maintenance", "set_bess_power",
                             "read_anomalies", "read_state") if n in used]
        text = ("已完成处置：" + "、".join(names)) if names else "已完成巡检。"
        return ModelReply(
            text=text + "。建议继续观察 SOC、关口需量和异常恢复情况。",
            usage={"prompt_tokens": 0, "completion_tokens": 0},
            meta=meta or {},
        )
