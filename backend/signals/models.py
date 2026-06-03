"""Dataclasses for normalized signal and audit records."""

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Dict, Optional


@dataclass
class SignalScores:
    institutional: float = 0.0
    technical: float = 0.0
    relative: float = 0.0
    event: float = 0.0
    risk_penalty: float = 0.0
    uncertainty: float = 0.0


@dataclass
class SignalCandidate:
    symbol: str
    strategy_name: str
    strategy_group: str
    timeframe: str
    signal_dt: datetime
    signal_date: date
    direction: str
    signal_status: str
    confidence_score: float
    context_adjusted_score: float
    scores: SignalScores = field(default_factory=SignalScores)
    market_context_id: Optional[int] = None
    summary: str = ""
    why_now: str = ""
    failure_condition: str = ""
    evidence: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SignalAuditRecord:
    symbol: str
    strategy_name: str
    audit_dt: datetime
    stage_reached: str
    decision: str
    reason: str
    evidence: Dict[str, Any] = field(default_factory=dict)


def to_dict(obj: Any) -> Dict[str, Any]:
    return asdict(obj)
