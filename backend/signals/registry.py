"""Strategy registry."""

from typing import Iterable, List

from backend.strategies.base import Strategy


class StrategyRegistry:
    def __init__(self) -> None:
        self._strategies: List[Strategy] = []

    def register(self, strategy: Strategy) -> None:
        self._strategies.append(strategy)

    def all(self) -> List[Strategy]:
        return list(self._strategies)

    def by_group(self, group: str) -> List[Strategy]:
        return [strategy for strategy in self._strategies if strategy.group == group]


def build_registry(strategies: Iterable[Strategy]) -> StrategyRegistry:
    registry = StrategyRegistry()
    for strategy in strategies:
        registry.register(strategy)
    return registry
