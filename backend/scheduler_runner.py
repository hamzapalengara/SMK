"""Entry point for the project-owned Hostinger scheduler."""

from pathlib import Path
import argparse
import sys


SOURCE_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = SOURCE_ROOT.parent if SOURCE_ROOT.name == "backend" else SOURCE_ROOT
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from core.scheduler import Scheduler, SchedulerAlreadyRunning, parse_now


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run due NSE pipeline scheduler jobs.")
    parser.add_argument("--config", default="scheduler_jobs.json", help="Scheduler config path.")
    parser.add_argument("--now", default=None, help="Override current time for testing, ISO format.")
    parser.add_argument("--dry-run", action="store_true", help="Show due jobs without executing them.")
    parser.add_argument("--ignore-state", action="store_true", help="Ignore duplicate-run state.")
    parser.add_argument("--run", dest="force_job", default=None, help="Force one job id to run.")
    parser.add_argument("--list", action="store_true", help="List configured jobs.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config_path = Path(args.config)
    if not config_path.is_absolute():
        source_config = SOURCE_ROOT / config_path
        config_path = source_config if source_config.exists() else RUNTIME_ROOT / config_path

    scheduler = Scheduler(root=RUNTIME_ROOT, config_path=config_path)
    now = parse_now(args.now, scheduler.timezone)

    if args.list:
        print(f"Scheduler timezone: {scheduler.timezone.key}")
        for job in scheduler.jobs:
            status = "enabled" if job.enabled else "disabled"
            print(f"{job.id}\t{status}\t{job.cron}\t{' '.join(job.command)}")
        return 0

    try:
        if args.force_job:
            return scheduler.force_run(args.force_job, now=now, dry_run=args.dry_run)
        return scheduler.run_due(now=now, dry_run=args.dry_run, ignore_state=args.ignore_state)
    except SchedulerAlreadyRunning as exc:
        print(f"Scheduler already running: {exc}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
