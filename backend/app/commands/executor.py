"""命令执行器。

生命周期：
    requested → validated → applied → verified
                          ↘ rejected
                          ↘ compensated（回读不一致）

约定：
* 写命令必须带 actor；agent 发起的写命令必须有 approved_by。
* 幂等键相同且参数一致，直接返回上次结果（cached=True）。
* 回读不一致就回滚到旧值，并发 command.compensated。
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta

from .schemas import Command, CommandRejected, CommandResult
from ..config import STATION
from ..kernel.events import new_id

WRITE_ACTIONS = {"set_bess_power", "clear_bess_override", "set_charger_limit"}
ALLOWED_ACTORS = {"operator", "agent", "system"}


class CommandExecutor:
    def __init__(self, sim) -> None:
        self.sim = sim
        self._cache: dict[str, tuple[str, dict]] = {}

    # ------------------------------------------------------------------
    # 对外
    # ------------------------------------------------------------------
    def execute(self, cmd: Command) -> CommandResult:
        command_id = new_id("cmd")
        fingerprint = self._fingerprint(cmd)

        if cmd.idempotency_key:
            hit = self._cache.get(cmd.idempotency_key)
            if hit is not None:
                saved_fp, saved = hit
                if saved_fp != fingerprint:
                    result = CommandResult(
                        ok=False, action=cmd.action, command_id=command_id,
                        code="idempotency_conflict",
                        message="同一幂等键对应了不同的命令内容",
                    )
                    self._record(cmd, result, [
                        ("command.rejected", cmd.target or "ST-01", {
                            "command_id": command_id, "code": result.code,
                            "message": result.message, "action": cmd.action,
                        }),
                    ])
                    return result
                payload = {**saved, "cached": True}
                return CommandResult(**payload)

        requested = ("command.requested", cmd.target or "ST-01", {
            "command_id": command_id,
            "action": cmd.action,
            "target": cmd.target,
            "params": cmd.params,
            "actor": cmd.actor,
            "approved_by": cmd.approved_by,
            "reason": cmd.reason,
            "dry_run": cmd.dry_run,
            "idempotency_key": cmd.idempotency_key,
        })

        try:
            self._validate(cmd)
        except CommandRejected as exc:
            result = CommandResult(
                ok=False, action=cmd.action, command_id=command_id,
                code=exc.code, message=exc.message,
            )
            self._record(cmd, result, [requested, (
                "command.rejected", cmd.target or "ST-01", {
                    "command_id": command_id, "code": exc.code,
                    "message": exc.message, "action": cmd.action,
                },
            )])
            return result

        validated = ("command.validated", cmd.target or "ST-01", {
            "command_id": command_id, "action": cmd.action,
        })
        if cmd.dry_run:
            result = CommandResult(
                ok=True, action=cmd.action, command_id=command_id,
                message="dry_run", intended=cmd.params,
            )
            self._record(cmd, result, [requested, validated, (
                "command.verified", cmd.target or "ST-01",
                {"command_id": command_id, "action": cmd.action, "dry_run": True},
            )])
            return result

        try:
            old, intended, observed = self._apply(cmd)
        except CommandRejected as exc:
            result = CommandResult(
                ok=False, action=cmd.action, command_id=command_id,
                code=exc.code, message=exc.message,
            )
            self._record(cmd, result, [requested, validated, (
                "command.rejected", cmd.target or "ST-01", {
                    "command_id": command_id, "code": exc.code,
                    "message": exc.message, "action": cmd.action,
                },
            )])
            return result

        delta = self._delta(intended, observed)
        applied = ("command.applied", cmd.target or "ST-01", {
            "command_id": command_id, "action": cmd.action,
            "intended": intended, "observed": observed,
        })

        if not self._verified(cmd, intended, observed):
            self._restore(cmd, old)
            result = CommandResult(
                ok=False, action=cmd.action, command_id=command_id,
                code="verify_failed", message="回读值与下发值不一致，已回滚",
                intended=intended, observed=observed, delta=delta,
            )
            self._record(cmd, result, [requested, validated, applied, (
                "command.compensated", cmd.target or "ST-01", {
                    "command_id": command_id, "action": cmd.action,
                    "intended": intended,
                    "observed": observed, "restored": old,
                },
            )])
            return result

        result = CommandResult(
            ok=True, action=cmd.action, command_id=command_id,
            intended=intended, observed=observed, delta=delta,
        )
        self._record(cmd, result, [requested, validated, applied, (
            "command.verified", cmd.target or "ST-01", {
                "command_id": command_id, "action": cmd.action,
                "intended": intended,
                "observed": observed, "delta": delta,
            },
        )])
        if cmd.idempotency_key:
            self._cache[cmd.idempotency_key] = (fingerprint, result.model_dump())
        return result

    # ------------------------------------------------------------------
    # 校验
    # ------------------------------------------------------------------
    def _validate(self, cmd: Command) -> None:
        if cmd.action not in WRITE_ACTIONS:
            raise CommandRejected("unknown_action", f"不支持的动作: {cmd.action}")
        if cmd.actor not in ALLOWED_ACTORS:
            raise CommandRejected("forbidden_actor", f"未知执行者: {cmd.actor}")
        if cmd.actor == "agent" and not cmd.approved_by:
            raise CommandRejected("approval_required", "Agent 的写命令必须经过人工授权")

        if cmd.action in ("set_bess_power", "clear_bess_override"):
            if cmd.target not in (None, "BESS-01"):
                raise CommandRejected("unknown_target", f"未知储能: {cmd.target}")

        if cmd.action == "set_bess_power":
            kw = self._num(cmd.params.get("kw"), "kw")
            duration = self._num(cmd.params.get("duration_s", 600), "duration_s")
            if abs(kw) > STATION["bess_power_kw"]:
                raise CommandRejected(
                    "power_limit",
                    f"|kw| 不能超过 {STATION['bess_power_kw']} kW，实际 {kw}",
                )
            if not (60 <= duration <= 3600):
                raise CommandRejected("duration_range", "duration_s 必须在 60–3600 秒")
            soc = self.sim.bess.soc
            if kw < -1 and soc >= STATION["bess_soc_max"] - 0.005:
                raise CommandRejected("soc_high", "SOC 已接近上限，禁止继续充电")
            if kw > 1 and soc <= STATION["bess_soc_min"] + 0.005:
                raise CommandRejected("soc_low", "SOC 已接近下限，禁止继续放电")
        elif cmd.action == "clear_bess_override":
            if cmd.target not in (None, "BESS-01"):
                raise CommandRejected("unknown_target", f"未知储能: {cmd.target}")
        elif cmd.action == "set_charger_limit":
            ch = self._charger(cmd.target)
            if ch is None:
                raise CommandRejected("unknown_target", f"未知充电桩: {cmd.target}")
            kw = self._num(cmd.params.get("kw"), "kw")
            if not (0 <= kw <= ch.rated_kw):
                raise CommandRejected(
                    "power_limit", f"kw 必须在 0–{ch.rated_kw}，实际 {kw}"
                )

    # ------------------------------------------------------------------
    # 应用 / 回读 / 回滚
    # ------------------------------------------------------------------
    def _apply(self, cmd: Command) -> tuple[dict, dict, dict]:
        if cmd.action == "set_bess_power":
            old = {
                "override_kw": self.sim.bess.override_kw,
                "override_until": (
                    self.sim.bess.override_until.isoformat()
                    if self.sim.bess.override_until else None
                ),
                "override_by": self.sim.bess.override_by,
                "override_reason": self.sim.bess.override_reason,
            }
            kw = float(cmd.params["kw"])
            duration = int(cmd.params.get("duration_s", 600))
            self.sim.apply_bess_override(
                kw, duration,
                by=cmd.approved_by or cmd.actor,
                reason=cmd.reason or cmd.action,
            )
            observed = self.sim.snapshot()["bess"].get("override") or {}
            intended = {"kw": kw, "duration_s": duration}
            return old, intended, observed

        if cmd.action == "clear_bess_override":
            old = {
                "override_kw": self.sim.bess.override_kw,
                "override_until": (
                    self.sim.bess.override_until.isoformat()
                    if self.sim.bess.override_until else None
                ),
                "override_by": self.sim.bess.override_by,
                "override_reason": self.sim.bess.override_reason,
            }
            self.sim.clear_bess_override(
                by=cmd.approved_by or cmd.actor,
                reason=cmd.reason or cmd.action,
            )
            observed = self.sim.snapshot()["bess"].get("override")
            return old, {"kw": None}, {"kw": None if observed is None else observed.get("kw")}

        # set_charger_limit
        ch = self._charger(cmd.target)
        assert ch is not None
        old = {"charger_id": ch.id, "limit_kw": ch.limit_kw}
        kw = float(cmd.params["kw"])
        self.sim.apply_charger_limit(ch.id, kw)
        observed = self.sim.snapshot()["chargers"]
        row = next(x for x in observed if x["id"] == ch.id)
        return old, {"charger_id": ch.id, "kw": kw}, {
            "charger_id": ch.id, "kw": row["limit_kw"],
        }

    def _verified(self, cmd: Command, intended: dict, observed: dict) -> bool:
        if cmd.action == "set_bess_power":
            return (
                observed.get("kw") is not None
                and abs(float(observed["kw"]) - float(intended["kw"])) < 0.01
            )
        if cmd.action == "clear_bess_override":
            return observed.get("kw") is None
        if cmd.action == "set_charger_limit":
            return (
                observed.get("kw") is not None
                and abs(float(observed["kw"]) - float(intended["kw"])) < 0.01
            )
        return False

    def _restore(self, cmd: Command, old: dict) -> None:
        if cmd.action in ("set_bess_power", "clear_bess_override"):
            # 补偿必须回到旧快照的绝对到期时刻与原始归属，而不是从当前
            # 虚拟时间起重新给 300 秒；否则会截短旧覆盖的剩余有效期。
            old_until = old.get("override_until")
            old_kw = old.get("override_kw")
            if old_kw is not None and old_until is not None:
                # 如果保存的授权在补偿时已经到期，就不能把一个过去的到期
                # 时间写回去，更不能重新激活它；保持“无覆盖”的失效状态。
                try:
                    expired = datetime.fromisoformat(str(old_until)) <= self.sim.t_virtual
                except (TypeError, ValueError):
                    expired = False
                if expired:
                    self.sim.clear_bess_override(
                        by="system", reason="expired before compensation",
                    )
                    return
            self.sim.restore_bess_override(
                kw=old_kw,
                until=old_until,
                by=old.get("override_by"),
                reason=old.get("override_reason") or "",
            )
        elif cmd.action == "set_charger_limit":
            ch = self._charger(old.get("charger_id"))
            if ch is None:
                return
            if old.get("limit_kw") is None:
                self.sim.clear_charger_limit(ch.id)
            else:
                self.sim.apply_charger_limit(ch.id, float(old["limit_kw"]))

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    def _record(self, cmd: Command, result: CommandResult,
                entries: list[tuple[str, str, dict]]) -> None:
        events = self.sim.record_events(entries)
        result.events = [e.seq for e in events]

    def _charger(self, charger_id: str | None):
        if not charger_id:
            return None
        for ch in self.sim.chargers:
            if ch.id == charger_id:
                return ch
        return None

    @staticmethod
    def _num(value, name: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise CommandRejected("bad_param", f"{name} 必须是数字")
        value = float(value)
        if not math.isfinite(value):
            raise CommandRejected("bad_param", f"{name} 必须是有限数")
        return value

    @staticmethod
    def _delta(intended: dict, observed: dict) -> dict:
        out = {}
        for k, v in intended.items():
            if isinstance(v, (int, float)) and isinstance(observed.get(k), (int, float)):
                out[k] = round(float(observed[k]) - float(v), 4)
        return out

    @staticmethod
    def _fingerprint(cmd: Command) -> str:
        body = cmd.model_dump(exclude={"idempotency_key"})
        return hashlib.sha256(
            json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
