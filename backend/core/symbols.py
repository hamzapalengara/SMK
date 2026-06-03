"""Symbol universe helpers."""

from typing import List, Optional

from .db import fetch_all


def get_symbols(
    index_label: Optional[str] = None,
    min_avg_turnover_lacs: Optional[float] = None,
    series: str = "EQ",
) -> List[str]:
    filters = [
        "b.series = %(series)s",
        "b.symbol NOT LIKE '%%ETF%%'",
        "b.symbol NOT LIKE '%%BEES%%'",
        "b.symbol NOT LIKE 'SETF%%'",
    ]
    params = {"series": series}

    if index_label:
        filters.append("m.index_label = %(index_label)s")
        params["index_label"] = index_label

    having = ""
    if min_avg_turnover_lacs is not None:
        having = "HAVING AVG(b.turnover_lacs) >= %(min_avg_turnover_lacs)s"
        params["min_avg_turnover_lacs"] = min_avg_turnover_lacs

    rows = fetch_all(
        f"""
        SELECT b.symbol
        FROM nse_bhav_data b
        LEFT JOIN nse_index_map m ON b.symbol = m.symbol
        WHERE {' AND '.join(filters)}
        GROUP BY b.symbol
        {having}
        ORDER BY b.symbol
        """,
        params,
    )
    return [row["symbol"] for row in rows]
