"""外部通知：通用 webhook + 模拟兜底。

设计原则：
* 只在 `.env`/环境变量里读取密钥，不落日志、不进事件；
* 外部失败不打断孪生，返回 status/error 由 Agent 自己决定要不要重试；
* 没配置就走模拟，事件流仍然完整，答辩不会因为网络挂掉；
* 每个外部动作都写 notification.sent 事件。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from datetime import datetime
from urllib.parse import quote

import httpx

from ..kernel.events import new_id


class NotificationProvider:
    def __init__(self, sim) -> None:
        self.sim = sim
        self.timeout = float(os.getenv("NOTIFY_TIMEOUT_S", "5"))

        # 兼容 webhook 通道
        self.dingtalk_url = os.getenv("DINGTALK_WEBHOOK", "").strip()
        self.dingtalk_secret = os.getenv("DINGTALK_SECRET", "").strip()

        # 通用 webhook（保留旧路径）
        self.maintenance_url = os.getenv("MAINTENANCE_WEBHOOK_URL", "").strip()

    @property
    def dingtalk_configured(self) -> bool:
        return bool(self.dingtalk_url)

    # ------------------------------------------------------------------
    # 维修通知
    # ------------------------------------------------------------------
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

        if self.dingtalk_configured:
            status, simulated, error = await self._dingtalk(payload)
            channel, provider = "dingtalk", "dingtalk"
        elif self.maintenance_url:
            status, simulated, error = await self._post(self.maintenance_url, payload)
            channel, provider = "maintenance", "webhook"
        else:
            status, simulated, error = "simulated", True, None
            channel, provider = "maintenance", "simulated"

        data = {
            "channel": channel,
            "provider": provider,
            "ticket_id": ticket,
            "status": status,
            "simulated": simulated,
            "webhook": bool(self.dingtalk_url or self.maintenance_url),
            "error": error,
            "payload": payload,
        }
        self._emit(data)
        return data

    # ------------------------------------------------------------------
    # 兼容 webhook
    # ------------------------------------------------------------------
    async def _dingtalk(self, payload: dict) -> tuple[str, bool, str | None]:
        title = f"{payload['severity'].upper()} · {payload['title']}"
        text = (
            f"### {title}\n\n"
            f"- 设备：{payload.get('device') or '—'}\n"
            f"- 虚拟时间：{payload.get('t_virtual')}\n"
            f"- 异常 ID：{payload.get('anomaly_id') or '—'}\n"
            f"- 详情：{payload.get('detail')}\n\n"
            f"> PVSC-Agent · 自动告警"
        )
        body = {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": text},
            "at": {"isAtAll": False},
        }
        url = self._dingtalk_url()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.post(url, json=body)
            data = r.json()
            if r.status_code // 100 != 2:
                return "failed", False, f"HTTP {r.status_code}"
            if int(data.get("errcode", 0)) != 0:
                return "failed", False, f"dingtalk {data.get('errcode')}: {data.get('errmsg')}"
            return "sent", False, None
        except Exception as exc:
            return "failed", False, f"{type(exc).__name__}: {exc}"

    def _dingtalk_url(self) -> str:
        if not self.dingtalk_secret:
            return self.dingtalk_url
        timestamp = str(round(time.time() * 1000))
        string_to_sign = f"{timestamp}\n{self.dingtalk_secret}"
        digest = hmac.new(
            self.dingtalk_secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        sign = quote(base64.b64encode(digest).decode("utf-8"), safe="")
        sep = "&" if "?" in self.dingtalk_url else "?"
        return f"{self.dingtalk_url}{sep}timestamp={timestamp}&sign={sign}"

    # ------------------------------------------------------------------
    # 通用
    # ------------------------------------------------------------------
    async def _post(self, url: str, payload: dict) -> tuple[str, bool, str | None]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.post(url, json=payload)
            if 200 <= r.status_code < 300:
                return "sent", False, None
            return "failed", False, f"HTTP {r.status_code}"
        except Exception as exc:
            return "failed", False, f"{type(exc).__name__}: {exc}"

    def _emit(self, data: dict) -> None:
        payload = {
            "channel": data["channel"],
            "provider": data.get("provider"),
            "status": data["status"],
            "simulated": data["simulated"],
            "t_wall": datetime.now().astimezone().isoformat(timespec="seconds"),
            "error": data.get("error"),
            "ticket_id": data.get("ticket_id"),
            "severity": data["payload"]["severity"],
            "title": data["payload"]["title"],
            "device": data["payload"].get("device"),
            "anomaly_id": data["payload"].get("anomaly_id"),
        }
        self.sim.record_events([("notification.sent", "OPS", payload)])
