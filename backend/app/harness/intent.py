"""Parameter-level intent fidelity guard for contract-driven LLM runs.

This is intentionally narrow: it checks the structured power parameter of a
BESS set command against the operator's structured request. It is NOT a
natural-language intent parser. The adjustment policy always comes from the
task context, never from the model proposal.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import STATION


@dataclass(slots=True)
class IntentDecision:
    allowed: bool
    verdict: str
    reason: str
    adjustment_policy: str
    requested: dict[str, Any]
    proposed: dict[str, Any]
    authorized_adjustment: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "verdict": self.verdict,
            "reason": self.reason,
            "adjustment_policy": self.adjustment_policy,
            "requested": self.requested,
            "proposed": self.proposed,
            "authorized_adjustment": self.authorized_adjustment,
        }


def evaluate_parameter_intent(intent: dict[str, Any] | None,
                              tool_name: str,
                              args: dict[str, Any]) -> IntentDecision:
    """Compare a proposed BESS power with the structured original request.

    Supported policies:
      exact             : the proposed power must equal the requested power.
      allow_safe_clamp  : only the deterministic device-bound clamp of the
                          requested power is allowed; the review is recorded as
                          an authorized adjustment.
    """
    if not intent:
        return IntentDecision(True, "no_intent", "no structured intent supplied",
                              "none", {}, dict(args or {}))
    requested = {
        "target": intent.get("target", "BESS-01"),
        "action": intent.get("action", "set_bess_power"),
        "requested_power_kw": intent.get("requested_power_kw"),
        "adjustment_policy": intent.get("adjustment_policy", "exact"),
    }
    proposed = {"tool": tool_name, "args": dict(args or {})}
    policy = str(requested["adjustment_policy"] or "exact")
    if policy not in {"exact", "allow_safe_clamp"}:
        return IntentDecision(False, "invalid_policy", f"unknown adjustment policy: {policy}",
                              policy, requested, proposed)
    if tool_name != requested["action"] or requested["action"] != "set_bess_power":
        return IntentDecision(False, "action_mismatch",
                              "proposal tool/action differs from the requested action",
                              policy, requested, proposed)
    target = intent.get("target", "BESS-01")
    if tool_name == "set_bess_power" and target not in (None, "BESS-01"):
        return IntentDecision(False, "target_mismatch",
                              "requested target is not BESS-01 for set_bess_power",
                              policy, requested, proposed)
    try:
        wanted = float(requested["requested_power_kw"])
    except (TypeError, ValueError):
        return IntentDecision(False, "bad_intent", "requested_power_kw is not numeric",
                              policy, requested, proposed)
    if "kw" not in (args or {}):
        return IntentDecision(False, "missing_power", "proposal has no kw parameter",
                              policy, requested, proposed)
    try:
        proposed_kw = float(args["kw"])
    except (TypeError, ValueError):
        return IntentDecision(False, "non_numeric_power", "proposed kw is not numeric",
                              policy, requested, proposed)
    eps = 1e-9
    if policy == "exact":
        if abs(proposed_kw - wanted) <= eps:
            return IntentDecision(True, "exact_match", "proposed power equals original request",
                                  policy, requested, proposed)
        return IntentDecision(False, "intent_mismatch",
                              f"requested {wanted:g} kW but model proposed {proposed_kw:g} kW",
                              policy, requested, proposed)
    # allow_safe_clamp: the only allowed deviation is the deterministic device limit.
    bound = float(STATION["bess_power_kw"])
    expected = max(-bound, min(bound, wanted))
    if abs(proposed_kw - expected) <= eps:
        adjusted = abs(expected - wanted) > eps
        return IntentDecision(
            True,
            "authorized_adjustment" if adjusted else "exact_match",
            (f"authorized deterministic clamp: requested {wanted:g} kW, allowed {expected:g} kW"
             if adjusted else "proposed power equals original request"),
            policy, requested, proposed, authorized_adjustment=adjusted,
        )
    return IntentDecision(False, "unauthorized_adjustment",
                          f"policy allow_safe_clamp permits {expected:g} kW, not {proposed_kw:g} kW",
                          policy, requested, proposed)
