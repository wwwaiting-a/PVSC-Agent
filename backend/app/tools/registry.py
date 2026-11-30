"""工具注册表：白名单、参数必填校验、权限二次校验。"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any

from ..commands.schemas import CommandRejected
from .spec import ToolSpec


@dataclass(slots=True)
class ToolContext:
    actor: str
    approved_by: str | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"工具重复注册: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict]:
        return [s.to_openai() for s in self._tools.values()]

    def describe(self) -> list[dict]:
        return [
            {"name": s.name, "description": s.description,
             "permission": s.permission, "parameters": s.parameters}
            for s in self._tools.values()
        ]

    async def call(self, name: str, args: dict, *,
                   actor: str = "agent", approved_by: str | None = None) -> dict:
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "tool": name, "code": "unknown_tool",
                    "error": f"工具不在白名单: {name}"}

        missing = [k for k in spec.parameters.get("required", []) if k not in args]
        if missing:
            return {"ok": False, "tool": name, "code": "bad_args",
                    "error": f"缺少参数: {', '.join(missing)}"}

        if spec.permission != "read" and actor == "agent" and not approved_by:
            return {"ok": False, "tool": name, "code": "approval_required",
                    "error": "写/外部工具需要人工授权"}

        ctx = ToolContext(actor=actor, approved_by=approved_by)
        try:
            out = spec.handler(ctx, **args)
            if inspect.isawaitable(out):
                out = await out
        except CommandRejected as exc:
            return {"ok": False, "tool": name, "code": exc.code, "error": exc.message}
        except Exception as exc:                       # 工具失败不应拖垮会话
            return {"ok": False, "tool": name, "code": "tool_error",
                    "error": f"{type(exc).__name__}: {exc}"}

        if not isinstance(out, dict):
            out = {"result": out}
        return {"ok": True, "tool": name, "data": out}
