"""Persistence helpers for normalized signals and audit records."""

import json
from typing import Iterable

from .models import SignalAuditRecord, SignalCandidate
from backend.core.db import execute_many


UPSERT_SIGNAL_SQL = """
INSERT INTO signal_candidates (
    symbol, strategy_name, strategy_group, timeframe,
    signal_dt, signal_date, direction, signal_status,
    confidence_score, context_adjusted_score,
    institutional_score, technical_score, relative_score, event_score,
    risk_penalty, uncertainty_score, market_context_id,
    summary, why_now, failure_condition, evidence_json
) VALUES (
    %(symbol)s, %(strategy_name)s, %(strategy_group)s, %(timeframe)s,
    %(signal_dt)s, %(signal_date)s, %(direction)s, %(signal_status)s,
    %(confidence_score)s, %(context_adjusted_score)s,
    %(institutional_score)s, %(technical_score)s, %(relative_score)s, %(event_score)s,
    %(risk_penalty)s, %(uncertainty_score)s, %(market_context_id)s,
    %(summary)s, %(why_now)s, %(failure_condition)s, %(evidence_json)s
)
ON DUPLICATE KEY UPDATE
    direction = VALUES(direction),
    signal_status = VALUES(signal_status),
    confidence_score = VALUES(confidence_score),
    context_adjusted_score = VALUES(context_adjusted_score),
    institutional_score = VALUES(institutional_score),
    technical_score = VALUES(technical_score),
    relative_score = VALUES(relative_score),
    event_score = VALUES(event_score),
    risk_penalty = VALUES(risk_penalty),
    uncertainty_score = VALUES(uncertainty_score),
    market_context_id = VALUES(market_context_id),
    summary = VALUES(summary),
    why_now = VALUES(why_now),
    failure_condition = VALUES(failure_condition),
    evidence_json = VALUES(evidence_json);
"""


INSERT_AUDIT_SQL = """
INSERT INTO signal_audit (
    symbol, strategy_name, audit_dt, stage_reached,
    decision, reason, evidence_json
) VALUES (
    %(symbol)s, %(strategy_name)s, %(audit_dt)s, %(stage_reached)s,
    %(decision)s, %(reason)s, %(evidence_json)s
)
"""


def _candidate_record(candidate: SignalCandidate) -> dict:
    return {
        "symbol": candidate.symbol,
        "strategy_name": candidate.strategy_name,
        "strategy_group": candidate.strategy_group,
        "timeframe": candidate.timeframe,
        "signal_dt": candidate.signal_dt,
        "signal_date": candidate.signal_date,
        "direction": candidate.direction,
        "signal_status": candidate.signal_status,
        "confidence_score": candidate.confidence_score,
        "context_adjusted_score": candidate.context_adjusted_score,
        "institutional_score": candidate.scores.institutional,
        "technical_score": candidate.scores.technical,
        "relative_score": candidate.scores.relative,
        "event_score": candidate.scores.event,
        "risk_penalty": candidate.scores.risk_penalty,
        "uncertainty_score": candidate.scores.uncertainty,
        "market_context_id": candidate.market_context_id,
        "summary": candidate.summary,
        "why_now": candidate.why_now,
        "failure_condition": candidate.failure_condition,
        "evidence_json": json.dumps(candidate.evidence, default=str),
    }


def _audit_record(record: SignalAuditRecord) -> dict:
    return {
        "symbol": record.symbol,
        "strategy_name": record.strategy_name,
        "audit_dt": record.audit_dt,
        "stage_reached": record.stage_reached,
        "decision": record.decision,
        "reason": record.reason,
        "evidence_json": json.dumps(record.evidence, default=str),
    }


def upsert_signal_candidates(candidates: Iterable[SignalCandidate]) -> int:
    return execute_many(UPSERT_SIGNAL_SQL, [_candidate_record(c) for c in candidates])


def insert_audit_records(records: Iterable[SignalAuditRecord]) -> int:
    return execute_many(INSERT_AUDIT_SQL, [_audit_record(r) for r in records])
