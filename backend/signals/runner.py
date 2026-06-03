"""Generic strategy runner scaffold."""

from datetime import datetime
from typing import Dict, Iterable, List, Tuple

from .models import SignalAuditRecord, SignalCandidate
from .persistence import insert_audit_records, upsert_signal_candidates
from backend.strategies.base import Strategy


def run_strategies(
    strategies: Iterable[Strategy],
    symbols: Iterable[str],
    features_by_symbol: Dict[str, dict],
    context: dict,
    audit_dt: datetime,
    persist: bool = True,
) -> Tuple[List[SignalCandidate], List[SignalAuditRecord]]:
    candidates: List[SignalCandidate] = []
    audit_records: List[SignalAuditRecord] = []

    for strategy in strategies:
        for symbol in symbols:
            features = features_by_symbol.get(symbol, {})
            result = strategy.evaluate(symbol=symbol, features=features, context=context)
            if result.candidate:
                candidates.append(result.candidate)
            if result.audit:
                audit_records.append(result.audit)
            elif not result.candidate:
                audit_records.append(
                    SignalAuditRecord(
                        symbol=symbol,
                        strategy_name=strategy.name,
                        audit_dt=audit_dt,
                        stage_reached=result.stage_reached or "unknown",
                        decision=result.decision or "rejected",
                        reason=result.reason or "No signal emitted.",
                        evidence=result.evidence,
                    )
                )

    if persist:
        upsert_signal_candidates(candidates)
        insert_audit_records(audit_records)

    return candidates, audit_records
