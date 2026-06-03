"""Audit helpers for rejected and near-miss strategy candidates."""

from datetime import datetime
from typing import Any, Dict

from .models import SignalAuditRecord


def rejection(
    symbol: str,
    strategy_name: str,
    stage: str,
    reason: str,
    evidence: Dict[str, Any],
    audit_dt: datetime,
) -> SignalAuditRecord:
    return SignalAuditRecord(
        symbol=symbol,
        strategy_name=strategy_name,
        audit_dt=audit_dt,
        stage_reached=stage,
        decision="rejected",
        reason=reason,
        evidence=evidence,
    )
