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

from ..config import AGENT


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
    """离线兜底：按当前状态选动作，行为可复现。"""

    name = "policy:offline"

    def __init__(self, sim) -> None:
        self.sim = sim
        self._seq = 0

    async def chat(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        used = {m.get("name") for m in messages if m.get("role") == "tool"}
        snap = self.sim.snapshot()
        active = snap.get("anomalies") or []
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

        if kind == "bess.over_temp":
            steps = [
                ("notify_maintenance", {
                    "severity": "critical", "title": "储能电芯过温",
                    "detail": detail, "device": subject,
                    "anomaly_id": anomaly.get("id"),
                }),
                ("set_bess_power", {
                    "kw": 0, "duration_s": 600,
                    "reason": "over-temp fail-safe",
                }),
                ("read_anomalies", {}),
            ]
        elif kind == "charger.fault":
            steps = [
                ("notify_maintenance", {
                    "severity": "warning", "title": f"{subject} 充电桩故障",
                    "detail": detail, "device": subject,
                    "anomaly_id": anomaly.get("id"),
                }),
            ]
        elif kind == "grid.overload":
            steps = [
                ("set_bess_power", {
                    "kw": 80 if snap["bess"]["soc"] > 0.2 else 0,
                    "duration_s": 600,
                    "reason": "peak shaving under grid overload",
                }),
                ("notify_maintenance", {
                    "severity": "warning", "title": "关口需量越限风险",
                    "detail": detail, "device": subject,
                    "anomaly_id": anomaly.get("id"),
                }),
            ]
        else:
            steps = [("read_state", {})]

        # 一次只返回一个动作：写/外部动作可以逐个审批，不会"批准一个带出全部"
        for name, args in steps:
            if name not in used:
                return self._reply([(name, args)])

        # 本地处置后复查：异常仍在 → 升级为电话
        if (kind == "bess.over_temp" and "read_anomalies" in used
                and "place_call" not in used):
            still = any(
                a.get("kind") == "bess.over_temp"
                for a in (snap.get("anomalies") or [])
            )
            if still:
                return self._reply([("place_call", {
                    "message": f"储能过温告警，{subject} 降额后仍未恢复，请立即处理。",
                    "urgency": "high", "device": subject,
                    "anomaly_id": anomaly.get("id"),
                })])

        return self._final(used)

    def _reply(self, calls: list[tuple[str, dict]]) -> ModelReply:
        out = []
        for name, args in calls:
            self._seq += 1
            out.append(ToolCall(id=f"policy_{self._seq}", name=name, args=args))
        return ModelReply(text="", tool_calls=out)

    @staticmethod
    def _final(used: set[str | None]) -> ModelReply:
        names = [n for n in ("notify_maintenance", "place_call",
                             "set_bess_power", "read_state") if n in used]
        text = ("已完成处置：" + "、".join(names)) if names else "已完成巡检。"
        return ModelReply(
            text=text + "。建议继续观察 SOC、关口需量和异常恢复情况。",
            usage={"prompt_tokens": 0, "completion_tokens": 0},
        )
