"""Base strategy contract."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from backend.signals.models import SignalAuditRecord, SignalCandidate


@dataclass
class StrategyResult:
    candidate: Optional[SignalCandidate] = None
    audit: Optional[SignalAuditRecord] = None
    stage_reached: str = ""
    decision: str = ""
    reason: str = ""
    evidence: Dict[str, Any] = field(default_factory=dict)


class Strategy:
    name: str
    group: str
    timeframe: str
    required_feature_sets: list[str]

    def evaluate(self, symbol: str, features: dict, context: dict) -> StrategyResult:
        raise NotImplementedError
