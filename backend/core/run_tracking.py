"""Data-load run tracking helpers."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
import json
from typing import Any, Dict, Iterator, Optional
from uuid import uuid4

from .db import execute


@dataclass
class DataLoadRun:
    run_id: str
    pipeline_name: str
    layer_name: str = "base"
    source_name: Optional[str] = None
    timeframe: Optional[str] = None
    target_date: Optional[date] = None
    rows_fetched: Optional[int] = None
    rows_inserted: Optional[int] = None
    rows_updated: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def set_counts(
        self,
        rows_fetched: Optional[int] = None,
        rows_inserted: Optional[int] = None,
        rows_updated: Optional[int] = None,
    ) -> None:
        if rows_fetched is not None:
            self.rows_fetched = rows_fetched
        if rows_inserted is not None:
            self.rows_inserted = rows_inserted
        if rows_updated is not None:
            self.rows_updated = rows_updated

    def add_metadata(self, **values: Any) -> None:
        self.metadata.update(values)


def start_run(
    pipeline_name: str,
    layer_name: str = "base",
    source_name: Optional[str] = None,
    timeframe: Optional[str] = None,
    target_date: Optional[date] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> DataLoadRun:
    run = DataLoadRun(
        run_id=f"{pipeline_name}:{uuid4().hex[:12]}",
        pipeline_name=pipeline_name,
        layer_name=layer_name,
        source_name=source_name,
        timeframe=timeframe,
        target_date=target_date,
        metadata=metadata or {},
    )
    execute(
        """
        INSERT INTO data_load_runs (
            run_id, pipeline_name, layer_name, source_name, timeframe,
            target_date, started_at, status, metadata_json
        ) VALUES (
            %(run_id)s, %(pipeline_name)s, %(layer_name)s, %(source_name)s, %(timeframe)s,
            %(target_date)s, %(started_at)s, 'running', %(metadata_json)s
        )
        """,
        {
            "run_id": run.run_id,
            "pipeline_name": run.pipeline_name,
            "layer_name": run.layer_name,
            "source_name": run.source_name,
            "timeframe": run.timeframe,
            "target_date": run.target_date,
            "started_at": datetime.now(),
            "metadata_json": json.dumps(run.metadata, default=str),
        },
    )
    return run


def finish_run(
    run: DataLoadRun,
    status: str,
    error_message: Optional[str] = None,
) -> None:
    execute(
        """
        UPDATE data_load_runs
        SET finished_at = %(finished_at)s,
            status = %(status)s,
            rows_fetched = %(rows_fetched)s,
            rows_inserted = %(rows_inserted)s,
            rows_updated = %(rows_updated)s,
            error_message = %(error_message)s,
            metadata_json = %(metadata_json)s
        WHERE run_id = %(run_id)s
        """,
        {
            "finished_at": datetime.now(),
            "status": status,
            "rows_fetched": run.rows_fetched,
            "rows_inserted": run.rows_inserted,
            "rows_updated": run.rows_updated,
            "error_message": error_message,
            "metadata_json": json.dumps(run.metadata, default=str),
            "run_id": run.run_id,
        },
    )


@contextmanager
def track_data_load(
    pipeline_name: str,
    layer_name: str = "base",
    source_name: Optional[str] = None,
    timeframe: Optional[str] = None,
    target_date: Optional[date] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Iterator[DataLoadRun]:
    run = start_run(
        pipeline_name=pipeline_name,
        layer_name=layer_name,
        source_name=source_name,
        timeframe=timeframe,
        target_date=target_date,
        metadata=metadata,
    )
    try:
        yield run
    except Exception as exc:
        finish_run(run, status="failed", error_message=str(exc))
        raise
    else:
        finish_run(run, status="success")
