"""外部通知：维修工单 + 电话。

默认是"可观测的模拟"：没有配置 webhook 时不发真实请求，
只生成工单号/通话号并写 notification.sent 事件。配置了
MAINTENANCE_WEBHOOK_URL / PHONE_WEBHOOK_URL 才真的 POST。
"""

from __future__ import annotations

import os
from datetime import datetime

import httpx

from ..kernel.events import new_id


class NotificationProvider:
    def __init__(self, sim) -> None:
        self.sim = sim
        self.maintenance_url = os.getenv("MAINTENANCE_WEBHOOK_URL", "").strip()
        self.phone_url = os.getenv("PHONE_WEBHOOK_URL", "").strip()
        self.timeout = float(os.getenv("NOTIFY_TIMEOUT_S", "5"))

    async def notify_maintenance(self, *, severity: str, title: str, detail: str,
                                 device: str = "", anomaly_id: str = "") -> dict:
        ticket = new_id("MT")
        payload = {
            "ticket_id": ticket,
            "severity": severity,
            "title": title,
            "detail": detail,
            "device": device,
            "anomaly_id": anomaly_id,
            "t_virtual": self.sim.t_virtual.isoformat(timespec="seconds"),
            "source": "PVSC-Agent",
        }
        status, simulated, error = await self._post(self.maintenance_url, payload)
        data = {
            "channel": "maintenance",
            "ticket_id": ticket,
            "status": status,
            "simulated": simulated,
            "webhook": bool(self.maintenance_url),
            "error": error,
            "payload": payload,
        }
        self._emit("maintenance.notice", data)
        return data

    async def place_call(self, *, to: str, message: str, urgency: str = "high",
                         device: str = "", anomaly_id: str = "") -> dict:
        call_id = new_id("CALL")
        payload = {
            "call_id": call_id,
            "to": to,
            "message": message,
            "urgency": urgency,
            "device": device,
            "anomaly_id": anomaly_id,
            "t_virtual": self.sim.t_virtual.isoformat(timespec="seconds"),
            "source": "PVSC-Agent",
        }
        status, simulated, error = await self._post(self.phone_url, payload)
        data = {
            "channel": "phone",
            "call_id": call_id,
            "to": to,
            "urgency": urgency,
            "device": device,
            "anomaly_id": anomaly_id,
            "status": status,
            "simulated": simulated,
            "webhook": bool(self.phone_url),
            "error": error,
        }
        self._emit("phone.call", data)
        return data

    async def _post(self, url: str, payload: dict) -> tuple[str, bool, str | None]:
        if not url:
            return "simulated", True, None
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.post(url, json=payload)
            if 200 <= r.status_code < 300:
                return "sent", False, None
            return "failed", False, f"HTTP {r.status_code}"
        except Exception as exc:                       # 外部失败不应打断孪生
            return "failed", False, f"{type(exc).__name__}: {exc}"

    def _emit(self, kind: str, data: dict) -> None:
        # notification.sent 是统一事件；payload 带 channel 区分维修/电话
        payload = {
            "channel": data["channel"],
            "status": data["status"],
            "simulated": data["simulated"],
            "t_wall": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        if data["channel"] == "maintenance":
            payload.update({"ticket_id": data["ticket_id"], "severity": data["payload"]["severity"],
                            "title": data["payload"]["title"], "device": data["payload"]["device"]})
        else:
            payload.update({"call_id": data["call_id"], "to": data["to"],
                            "urgency": data.get("urgency"),
                            "device": data.get("device", "")})
        self.sim.record_events([("notification.sent", "OPS", payload)])
