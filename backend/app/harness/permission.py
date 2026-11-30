"""权限门：读自动；写/外部动作要授权。"""

from __future__ import annotations

from ..tools.spec import ToolSpec


def is_high_risk(spec: ToolSpec) -> bool:
    return spec.permission != "read"


def approval_actor(auto_approve: bool, actor: str) -> str | None:
    if auto_approve:
        return "auto:AGENT_AUTO_APPROVE"
    return f"user:{actor}"
