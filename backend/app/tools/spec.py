"""工具描述：给 LLM 的 schema 和执行元数据。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict
    permission: str                  # read | write | external
    handler: Callable[..., Any] | Callable[..., Awaitable[Any]]

    def to_openai(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }
