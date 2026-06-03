"""Small cron-style scheduler for Hostinger-managed pipeline jobs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set
from zoneinfo import ZoneInfo
import json
import os
import shutil
import subprocess
import sys

from .run_tracking import track_data_load


class SchedulerAlreadyRunning(RuntimeError):
    """Raised when another scheduler process owns the runtime lock."""


@dataclass
class SchedulerJob:
    id: str
    cron: str
    command: List[str]
    enabled: bool = True
    description: str = ""
    window: Optional[Dict[str, str]] = None
    timeout_minutes: int = 30
    env: Dict[str, str] = field(default_factory=dict)


def load_jobs(config: Dict[str, Any]) -> List[SchedulerJob]:
    jobs = []
    for item in config.get("jobs", []):
        jobs.append(
            SchedulerJob(
                id=item["id"],
                cron=item["cron"],
                command=list(item["command"]),
                enabled=bool(item.get("enabled", True)),
                description=item.get("description", ""),
                window=item.get("window"),
                timeout_minutes=int(item.get("timeout_minutes", 30)),
                env={str(k): str(v) for k, v in item.get("env", {}).items()},
            )
        )
    return jobs


def parse_now(value: Optional[str], timezone: ZoneInfo) -> datetime:
    if not value:
        return datetime.now(timezone)
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone)
    return parsed.astimezone(timezone)


def _parse_number(value: str, minimum: int, maximum: int) -> int:
    number = int(value)
    if number < minimum or number > maximum:
        raise ValueError(f"Cron value {number} outside {minimum}-{maximum}")
    return number


def _expand_cron_field(expr: str, minimum: int, maximum: int, normalize_dow: bool = False) -> Optional[Set[int]]:
    expr = expr.strip()
    if expr == "*":
        return None

    values: Set[int] = set()
    for part in expr.split(","):
        part = part.strip()
        if not part:
            continue

        step = 1
        if "/" in part:
            base, step_text = part.split("/", 1)
            step = int(step_text)
        else:
            base = part

        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            start = _parse_number(start_text, minimum, maximum)
            end = _parse_number(end_text, minimum, maximum)
        else:
            start = end = _parse_number(base, minimum, maximum)

        if start > end:
            raise ValueError(f"Invalid cron range {start}-{end}")

        for value in range(start, end + 1, step):
            if normalize_dow and value == 0:
                values.add(7)
            else:
                values.add(value)

    return values


def _field_matches(allowed: Optional[Set[int]], value: int) -> bool:
    return allowed is None or value in allowed


def cron_matches(expr: str, now: datetime) -> bool:
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError(f"Expected 5 cron fields, got {len(parts)}: {expr}")

    minute, hour, day, month, dow = parts
    return (
        _field_matches(_expand_cron_field(minute, 0, 59), now.minute)
        and _field_matches(_expand_cron_field(hour, 0, 23), now.hour)
        and _field_matches(_expand_cron_field(day, 1, 31), now.day)
        and _field_matches(_expand_cron_field(month, 1, 12), now.month)
        and _field_matches(_expand_cron_field(dow, 0, 7, normalize_dow=True), now.isoweekday())
    )


def _time_to_minutes(value: str) -> int:
    hour_text, minute_text = value.split(":", 1)
    hour = int(hour_text)
    minute = int(minute_text)
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        raise ValueError(f"Invalid time value: {value}")
    return hour * 60 + minute


def window_matches(window: Optional[Dict[str, str]], now: datetime) -> bool:
    if not window:
        return True

    start = _time_to_minutes(window["start"])
    end = _time_to_minutes(window["end"])
    current = now.hour * 60 + now.minute

    if start <= end:
        return start <= current <= end
    return current >= start or current <= end


def scheduled_key(job: SchedulerJob, now: datetime) -> str:
    return f"{job.id}:{now.strftime('%Y%m%d%H%M')}"


class Scheduler:
    def __init__(self, root: Path, config_path: Path):
        self.root = root
        self.config_path = config_path
        self.config = json.loads(config_path.read_text(encoding="utf-8"))
        self.timezone = ZoneInfo(self.config.get("timezone", "Asia/Kolkata"))
        self.jobs = load_jobs(self.config)
        self.runtime_dir = root / self.config.get("runtime_dir", "runtime")
        self.state_path = self.runtime_dir / self.config.get("state_file", "scheduler_state.json")
        self.lock_dir = self.runtime_dir / self.config.get("lock_dir", "scheduler.lock")
        self.lock_timeout_minutes = int(self.config.get("lock_timeout_minutes", 120))
        self.global_env = {str(k): str(v) for k, v in self.config.get("env", {}).items()}

    def get_job(self, job_id: str) -> SchedulerJob:
        for job in self.jobs:
            if job.id == job_id:
                return job
        raise KeyError(f"Unknown scheduler job: {job_id}")

    def load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return {"last_run_key": {}}
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def save_state(self, state: Dict[str, Any]) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        temp_path = self.state_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(self.state_path)

    def acquire_lock(self) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.lock_dir.mkdir()
        except FileExistsError:
            age_seconds = datetime.now().timestamp() - self.lock_dir.stat().st_mtime
            if age_seconds <= self.lock_timeout_minutes * 60:
                raise SchedulerAlreadyRunning(f"Lock exists: {self.lock_dir}")
            shutil.rmtree(self.lock_dir)
            self.lock_dir.mkdir()

        lock_meta = {
            "pid": os.getpid(),
            "started_at": datetime.now().isoformat(timespec="seconds"),
        }
        (self.lock_dir / "lock.json").write_text(json.dumps(lock_meta, indent=2), encoding="utf-8")

    def release_lock(self) -> None:
        if self.lock_dir.exists():
            shutil.rmtree(self.lock_dir)

    def due_jobs(self, now: datetime, ignore_state: bool = False) -> List[SchedulerJob]:
        state = self.load_state()
        last_run_key = state.get("last_run_key", {})
        due = []

        for job in self.jobs:
            if not job.enabled:
                continue
            if not cron_matches(job.cron, now):
                continue
            if not window_matches(job.window, now):
                continue
            if not ignore_state and last_run_key.get(job.id) == scheduled_key(job, now):
                continue
            due.append(job)

        return due

    def expand_command(self, command: Iterable[str]) -> List[str]:
        python_path = self.root / "venv" / "bin" / "python"
        script_root = self.root if (self.root / "nse_signals.py").exists() else self.root / "backend"
        tokens = {
            "{root}": str(self.root),
            "{script_root}": str(script_root),
            "{python}": str(python_path) if python_path.exists() else sys.executable,
            "{bash}": "/bin/bash" if os.name != "nt" else "bash",
        }
        expanded = []
        for item in command:
            value = str(item)
            for token, replacement in tokens.items():
                value = value.replace(token, replacement)
            expanded.append(value)
        return expanded

    def run_job(self, job: SchedulerJob, now: datetime, dry_run: bool = False) -> int:
        command = self.expand_command(job.command)
        key = scheduled_key(job, now)

        if dry_run:
            print(f"DRY RUN {job.id}: {' '.join(command)}")
            return 0

        env = os.environ.copy()
        env.update(self.global_env)
        env.update(job.env)

        print(f"START {job.id}: {' '.join(command)}")
        with track_data_load(
            pipeline_name=f"scheduler_{job.id}",
            layer_name="orchestration",
            source_name="hostinger_cron",
            metadata={
                "job_id": job.id,
                "cron": job.cron,
                "scheduled_key": key,
                "command": command,
            },
        ) as run:
            result = subprocess.run(
                command,
                cwd=str(self.root),
                env=env,
                timeout=job.timeout_minutes * 60,
                check=False,
            )
            run.add_metadata(returncode=result.returncode)
            if result.returncode != 0:
                raise RuntimeError(f"{job.id} failed with exit code {result.returncode}")

        state = self.load_state()
        state.setdefault("last_run_key", {})[job.id] = key
        state.setdefault("last_run_at", {})[job.id] = now.isoformat(timespec="seconds")
        self.save_state(state)
        print(f"OK {job.id}")
        return 0

    def run_due(self, now: datetime, dry_run: bool = False, ignore_state: bool = False) -> int:
        due = self.due_jobs(now=now, ignore_state=ignore_state)
        if not due:
            print(f"No due scheduler jobs at {now.isoformat(timespec='seconds')}")
            return 0

        if dry_run:
            print(f"Due scheduler jobs at {now.isoformat(timespec='seconds')}:")
            for job in due:
                self.run_job(job, now=now, dry_run=True)
            return 0

        self.acquire_lock()
        try:
            for job in due:
                self.run_job(job, now=now, dry_run=False)
        finally:
            self.release_lock()
        return 0

    def force_run(self, job_id: str, now: datetime, dry_run: bool = False) -> int:
        job = self.get_job(job_id)
        if dry_run:
            return self.run_job(job, now=now, dry_run=True)

        self.acquire_lock()
        try:
            return self.run_job(job, now=now, dry_run=False)
        finally:
            self.release_lock()
