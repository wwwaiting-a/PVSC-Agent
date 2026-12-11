"""Jev 快速决策适配器。

Jev（TypeSafe System One）不做自然语言生成，只在给定选项里返回
choice / score / 置信度。这里把它限制在“策略选择”这一层：

* 它选择 notify_only / derate_bess / shave_peak / monitor 等策略；
* 具体命令参数仍由 PolicyModel 映射；
* 命令仍经过 CommandExecutor 校验、回读和补偿；
* Jev 不可用或置信度不足时，完全退回原有 PolicyModel。

这个文件不依赖 Jev 在线可用；没有 key 时 available=False。
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

import httpx

from ..config import JEV


class JevError(RuntimeError):
    pass


@dataclass(slots=True)
class JevDecision:
    strategy: str
    confidence: float
    severity: float | None
    needs_human: bool
    latency_ms: float
    model: str
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "strategy": self.strategy,
            "confidence": round(self.confidence, 4),
            "severity": self.severity,
            "needs_human": self.needs_human,
            "latency_ms": self.latency_ms,
            "model": self.model,
        }


class JevClient:
    """最小客户端：只实现 /systemone 的结构化判断。"""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        enabled: bool | None = None,
    ) -> None:
        if api_key is None:
            self.api_key = (
                os.getenv("JEV_API_KEY", "").strip()
                or os.getenv("TYPESAFE_API_KEY", "").strip()
                or os.getenv("OPENROUTER_API_KEY", "").strip()
            )
        else:
            self.api_key = api_key.strip()
        self.base_url = (base_url or os.getenv("JEV_BASE_URL", "")
                         or str(JEV["base_url"])).rstrip("/")
        self.model = model or os.getenv("JEV_MODEL", str(JEV["model"]))
        self.timeout = float(timeout if timeout is not None else JEV["timeout_s"])
        self.enabled = bool(JEV["enabled"] if enabled is None else enabled)
        self.name = f"jev:{self.model}"

    @property
    def available(self) -> bool:
        return self.enabled and bool(self.api_key)

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "available": self.available,
            "model": self.model,
            "base_url": self.base_url,
            "timeout_s": self.timeout,
            "min_confidence": float(JEV["min_confidence"]),
        }

    async def decide(self, state: str, *, kind: str,
                     strategies: list[str]) -> JevDecision:
        if not self.available:
            raise JevError("JEV 未启用或缺少 JEV_API_KEY")
        questions = {
            "strategy": {
                "type": "choice",
                "instructions": "给定当前站级状态和异常，选择最合适的处置策略。",
                "criteria": self._criteria(kind, strategies),
            },
            "severity": {
                "type": "score",
                "instructions": "评估该异常对站级安全和运行的严重程度。",
                "criteria": ["低", "较低", "中", "高", "严重"],
            },
            "needs_human": {
                "type": "noul",
                "instructions": "该处置是否需要人工确认后才能执行。",
                "criteria": {
                    "true": "涉及设备安全、写操作或信息不足",
                    "false": "只读、通知或低风险动作",
                },
            },
        }
        payload = {"model": self.model, "state": state, "questions": questions}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        # OpenRouter 建议带上来源头；TypeSafe 直连时忽略。
        if "openrouter.ai" in self.base_url:
            headers["HTTP-Referer"] = "https://github.com/wwwaiting-a/PVSC-Agent"
            headers["X-Title"] = "PVSC-Agent"
        url = f"{self.base_url}/systemone"
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, json=payload, headers=headers)
        except Exception as exc:
            raise JevError(f"Jev 请求失败: {type(exc).__name__}: {exc}") from exc
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        if resp.status_code >= 400:
            raise JevError(f"Jev HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            data = resp.json()
        except Exception as exc:
            raise JevError(f"Jev 响应不是 JSON: {exc}") from exc

        strategy = self._extract_choice(data, "strategy")
        if strategy not in strategies:
            raise JevError(f"Jev 返回未知策略: {strategy}")
        confidence = self._extract_confidence(data, "strategy")
        severity = self._extract_score(data, "severity")
        needs_human = self._extract_bool(data, "needs_human")
        return JevDecision(
            strategy=strategy,
            confidence=confidence,
            severity=severity,
            needs_human=needs_human,
            latency_ms=latency_ms,
            model=self.model,
            raw=data,
        )

    # ------------------------------------------------------------------
    # 响应解析：官方结构是 answers.<question>，同时兼容 results/questions 包装
    # ------------------------------------------------------------------
    @staticmethod
    def _criteria(kind: str, strategies: list[str]) -> dict[str, str]:
        text = {
            "notify_only": "仅通知运维，等待人工确认，不自动改变设备状态",
            "monitor": "只读取异常并继续观察，暂不执行动作",
            "derate_bess": "降低或停止储能出力，优先控制温升",
            "shave_peak": "用储能削峰，降低关口负载",
        }
        return {s: text.get(s, s) for s in strategies}

    @staticmethod
    def _question(data: dict, key: str) -> dict:
        if not isinstance(data, dict):
            return {}
        candidates = [
            (data.get("answers") or {}).get(key) if isinstance(data.get("answers"), dict) else None,
            data.get(key),
            (data.get("results") or {}).get(key) if isinstance(data.get("results"), dict) else None,
            (data.get("questions") or {}).get(key) if isinstance(data.get("questions"), dict) else None,
            (data.get("data") or {}).get(key) if isinstance(data.get("data"), dict) else None,
            (data.get("choices") or {}).get(key) if isinstance(data.get("choices"), dict) else None,
        ]
        for item in candidates:
            if isinstance(item, dict):
                return item
        return {}

    @classmethod
    def _extract_choice(cls, data: dict, key: str) -> str:
        q = cls._question(data, key)
        for field in ("choice", "value", "selected", "label"):
            value = q.get(field)
            if isinstance(value, str) and value:
                return value
        value = data.get(key) if isinstance(data, dict) else None
        return value if isinstance(value, str) else ""

    @classmethod
    def _extract_confidence(cls, data: dict, key: str) -> float:
        q = cls._question(data, key)
        for field in ("confidence", "score", "probability", "prob"):
            value = q.get(field)
            if isinstance(value, (int, float)):
                return max(0.0, min(1.0, float(value)))
        value = data.get("confidence") if isinstance(data, dict) else None
        return max(0.0, min(1.0, float(value))) if isinstance(value, (int, float)) else 0.0

    @classmethod
    def _extract_score(cls, data: dict, key: str) -> float | None:
        q = cls._question(data, key)
        for field in ("score", "value", "level", "label"):
            value = q.get(field)
            if isinstance(value, (int, float)):
                return float(value)
            if isinstance(value, str):
                try:
                    return float(value)
                except ValueError:
                    pass
        value = data.get("score") if isinstance(data, dict) else None
        return float(value) if isinstance(value, (int, float)) else None

    @classmethod
    def _extract_bool(cls, data: dict, key: str) -> bool:
        q = cls._question(data, key)
        # 官方 noul 返回 0-1 的概率
        noul = q.get("noul")
        if isinstance(noul, (int, float)):
            return float(noul) >= 0.5
        for field in ("value", "boolean", "bool", "choice"):
            value = q.get(field)
            if isinstance(value, bool):
                return value
            if isinstance(value, int) and value in (0, 1):
                return bool(value)
            if isinstance(value, str):
                if value.lower() in ("true", "yes", "1"):
                    return True
                if value.lower() in ("false", "no", "0"):
                    return False
        value = data.get("needs_human") if isinstance(data, dict) else None
        if isinstance(value, bool):
            return value
        return False
