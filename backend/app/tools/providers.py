"""外部通知：钉钉真消息 + 阿里云语音真电话 + 通用 webhook + 模拟兜底。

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
import json
import os
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import quote
from xml.sax.saxutils import escape

import httpx

from ..kernel.events import new_id


class NotificationProvider:
    def __init__(self, sim) -> None:
        self.sim = sim
        self.timeout = float(os.getenv("NOTIFY_TIMEOUT_S", "5"))

        # 钉钉群机器人
        self.dingtalk_url = os.getenv("DINGTALK_WEBHOOK", "").strip()
        self.dingtalk_secret = os.getenv("DINGTALK_SECRET", "").strip()

        # 通用 webhook（保留旧路径）
        self.maintenance_url = os.getenv("MAINTENANCE_WEBHOOK_URL", "").strip()
        self.phone_url = os.getenv("PHONE_WEBHOOK_URL", "").strip()

        # 阿里云语音通知
        self.voice_provider = os.getenv("VOICE_PROVIDER", "twilio").strip().lower()
        self.aliyun_id = os.getenv("ALIYUN_ACCESS_KEY_ID", "").strip()
        self.aliyun_secret = os.getenv("ALIYUN_ACCESS_KEY_SECRET", "").strip()
        self.aliyun_region = os.getenv("ALIYUN_VOICE_REGION", "cn-hangzhou").strip()
        self.aliyun_tts_code = os.getenv("ALIYUN_TTS_CODE", "").strip()
        self.aliyun_caller = os.getenv("ALIYUN_CALLED_SHOW_NUMBER", "").strip()
        self.aliyun_content_key = os.getenv("ALIYUN_TTS_CONTENT_KEY", "content").strip()

        # Twilio 试用号
        self.twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        self.twilio_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        self.twilio_from = os.getenv("TWILIO_FROM_NUMBER", "").strip()
        self.twilio_language = os.getenv("TWILIO_LANGUAGE", "zh-CN").strip()
        self.twilio_voice = os.getenv("TWILIO_VOICE", "Polly.Zhiyu").strip()

    # ------------------------------------------------------------------
    # 属性：给 API / UI 看配置状态
    # ------------------------------------------------------------------
    @property
    def dingtalk_configured(self) -> bool:
        return bool(self.dingtalk_url)

    @property
    def voice_configured(self) -> bool:
        if self.voice_provider == "twilio":
            return all([self.twilio_sid, self.twilio_token, self.twilio_from])
        if self.voice_provider == "aliyun":
            return all([self.aliyun_id, self.aliyun_secret,
                        self.aliyun_tts_code, self.aliyun_caller])
        return False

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
    # 电话
    # ------------------------------------------------------------------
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

        if self.voice_provider == "twilio" and self.voice_configured:
            status, simulated, error, call_id = await self._twilio_call(payload)
            provider = "twilio"
        elif self.voice_provider == "aliyun" and self.voice_configured:
            status, simulated, error, call_id = await self._aliyun_call(payload)
            provider = "aliyun"
        elif self.phone_url:
            status, simulated, error = await self._post(self.phone_url, payload)
            provider = "webhook"
        else:
            status, simulated, error = "simulated", True, None
            provider = "simulated"

        data = {
            "channel": "phone",
            "provider": provider,
            "call_id": call_id,
            "to": to,
            "urgency": urgency,
            "device": device,
            "anomaly_id": anomaly_id,
            "status": status,
            "simulated": simulated,
            "webhook": bool(self.phone_url or self.voice_configured),
            "error": error,
        }
        self._emit(data)
        return data

    # ------------------------------------------------------------------
    # 钉钉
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
    # Twilio 试用号：Calls API + 内联 TwiML
    # ------------------------------------------------------------------
    async def _twilio_call(self, payload: dict) -> tuple[str, bool, str | None, str]:
        text = escape(payload["message"][:300])
        voice_attr = f' voice="{self.twilio_voice}"' if self.twilio_voice else ""
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Say language="{self.twilio_language}"{voice_attr}>{text}</Say>'
            '<Pause length="1"/>'
            f'<Say language="{self.twilio_language}"{voice_attr}>{text}</Say>'
            "</Response>"
        )
        url = (
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{self.twilio_sid}/Calls.json"
        )
        data = {
            "To": payload["to"],
            "From": self.twilio_from,
            "Twiml": twiml,
        }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(
                    url, data=data,
                    auth=(self.twilio_sid, self.twilio_token),
                )
            if r.status_code // 100 != 2:
                try:
                    body = r.json()
                    detail = f"{body.get('code')}: {body.get('message')}"
                except Exception:
                    detail = r.text[:300]
                return "failed", False, f"twilio {r.status_code} {detail}", payload["call_id"]
            body = r.json()
            sid = str(body.get("sid") or payload["call_id"])
            state = body.get("status")
            if state in ("failed", "busy", "no-answer", "canceled"):
                return "failed", False, f"twilio call {state}", sid
            return "sent", False, None, sid
        except Exception as exc:
            return "failed", False, f"{type(exc).__name__}: {exc}", payload["call_id"]

    # ------------------------------------------------------------------
    # 阿里云语音通知：SingleCallByTts
    # ------------------------------------------------------------------
    async def _aliyun_call(self, payload: dict) -> tuple[str, bool, str | None, str]:
        params = {
            "AccessKeyId": self.aliyun_id,
            "Action": "SingleCallByTts",
            "Format": "JSON",
            "RegionId": self.aliyun_region,
            "SignatureMethod": "HMAC-SHA1",
            "SignatureNonce": uuid.uuid4().hex,
            "SignatureVersion": "1.0",
            "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Version": "2017-05-25",
            "CalledNumber": payload["to"],
            "CalledShowNumber": self.aliyun_caller,
            "TtsCode": self.aliyun_tts_code,
            "TtsParam": json.dumps(
                {self.aliyun_content_key: payload["message"][:120]},
                ensure_ascii=False,
            ),
            "PlayTimes": 1,
        }
        params["Signature"] = self._aliyun_sign(params, self.aliyun_secret)
        query = "&".join(
            f"{quote(k, safe='~')}={quote(str(v), safe='~')}"
            for k, v in sorted(params.items())
        )
        url = f"https://dyvmsapi.aliyuncs.com/?{query}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(url)
            data = r.json()
            if r.status_code // 100 != 2:
                return "failed", False, f"HTTP {r.status_code}", payload["call_id"]
            if data.get("Code") != "OK":
                return (
                    "failed", False,
                    f"aliyun {data.get('Code')}: {data.get('Message')}",
                    payload["call_id"],
                )
            return "sent", False, None, str(data.get("CallId") or payload["call_id"])
        except Exception as exc:
            return "failed", False, f"{type(exc).__name__}: {exc}", payload["call_id"]

    @staticmethod
    def _aliyun_sign(params: dict, secret: str) -> str:
        canonical = "&".join(
            f"{quote(k, safe='~')}={quote(str(v), safe='~')}"
            for k, v in sorted(params.items())
        )
        string_to_sign = "GET&%2F&" + quote(canonical, safe="~")
        digest = hmac.new(
            f"{secret}&".encode("utf-8"),
            string_to_sign.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        return base64.b64encode(digest).decode("utf-8")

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
        }
        if data["channel"] in ("dingtalk", "maintenance"):
            payload.update({
                "ticket_id": data.get("ticket_id"),
                "severity": data["payload"]["severity"],
                "title": data["payload"]["title"],
                "device": data["payload"].get("device"),
                "anomaly_id": data["payload"].get("anomaly_id"),
            })
        else:
            payload.update({
                "call_id": data.get("call_id"),
                "to": data.get("to"),
                "urgency": data.get("urgency"),
                "device": data.get("device"),
                "anomaly_id": data.get("anomaly_id"),
            })
        self.sim.record_events([("notification.sent", "OPS", payload)])
