"""Agent token 用量汇总：内存会话 + trace 文件。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def _usage_of(d: dict) -> tuple[int, int, int]:
    u = d.get("usage") or {}
    p = int(u.get("prompt_tokens") or 0)
    c = int(u.get("completion_tokens") or 0)
    t = int(u.get("total_tokens") or (p + c))
    return p, c, t


def collect_usage(trace_dir: str | Path, sessions: list) -> dict:
    rows: dict[str, dict] = {}

    trace_dir = Path(trace_dir)
    if trace_dir.exists():
        for path in trace_dir.glob("*.json"):
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            sid = d.get("id")
            if not sid:
                continue
            p, c, t = _usage_of(d)
            rows[sid] = {
                "id": sid,
                "created_at": d.get("created_at", ""),
                "trigger": d.get("trigger", "?"),
                "model": d.get("model", "?"),
                "status": d.get("status", "?"),
                "prompt_tokens": p,
                "completion_tokens": c,
                "total_tokens": t,
            }

    live_ids: set[str] = set()
    for s in sessions:
        d = s.to_dict() if hasattr(s, "to_dict") else dict(s)
        sid = d.get("id")
        if not sid:
            continue
        p, c, t = _usage_of(d)
        rows[sid] = {
            "id": sid,
            "created_at": d.get("created_at", ""),
            "trigger": d.get("trigger", "?"),
            "model": d.get("model", "?"),
            "status": d.get("status", "?"),
            "prompt_tokens": p,
            "completion_tokens": c,
            "total_tokens": t,
        }
        live_ids.add(sid)

    values = list(rows.values())
    total = sum(x["total_tokens"] for x in values)
    prompt = sum(x["prompt_tokens"] for x in values)
    completion = sum(x["completion_tokens"] for x in values)
    today = datetime.now().astimezone().date().isoformat()
    today_rows = [x for x in values if str(x["created_at"])[:10] == today]
    live_rows = [x for x in values if x["id"] in live_ids]

    def bucket(key: str) -> dict:
        out: dict[str, dict] = {}
        for x in values:
            k = str(x.get(key) or "?")
            b = out.setdefault(k, {"sessions": 0, "tokens": 0})
            b["sessions"] += 1
            b["tokens"] += x["total_tokens"]
        return out

    return {
        "total_tokens": total,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "sessions": len(values),
        "today": today,
        "today_tokens": sum(x["total_tokens"] for x in today_rows),
        "today_sessions": len(today_rows),
        "live_tokens": sum(x["total_tokens"] for x in live_rows),
        "live_sessions": len(live_rows),
        "auto_tokens": sum(x["total_tokens"] for x in values if x["trigger"] == "anomaly"),
        "manual_tokens": sum(x["total_tokens"] for x in values if x["trigger"] == "manual"),
        "by_trigger": bucket("trigger"),
        "by_model": bucket("model"),
        "recent": sorted(values, key=lambda x: x["created_at"], reverse=True)[:10],
    }
