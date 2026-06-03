"""Trading-date helpers."""

from datetime import date, datetime
from typing import Optional

from .db import fetch_all


def parse_yyyymmdd(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def latest_trade_date(series: str = "EQ") -> Optional[date]:
    rows = fetch_all(
        """
        SELECT MAX(trade_date) AS trade_date
        FROM nse_bhav_data
        WHERE series = %(series)s
        """,
        {"series": series},
    )
    value = rows[0]["trade_date"] if rows else None
    return value
