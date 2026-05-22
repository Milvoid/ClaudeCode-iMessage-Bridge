#!/usr/bin/env python3
import argparse
import json
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from schedule_manager import schedule_manager  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Update an active ClaudeBridge schedule.")
    parser.add_argument("--id", required=True, help="Schedule UUID")
    parser.add_argument("--title", help="New schedule title")
    parser.add_argument("--description", help="New schedule description")
    parser.add_argument("--prompt", help="New prompt to send when due")
    parser.add_argument("--run-at", help="New run time, e.g. '2026-05-04 22:30'")
    parser.add_argument(
        "--recurring",
        choices=["none", "daily", "hourly", "weekly"],
        help="Set repeat interval, or 'none' to disable recurring.",
    )
    args = parser.parse_args()

    if not any([
        args.title is not None,
        args.description is not None,
        args.prompt is not None,
        args.run_at is not None,
        args.recurring is not None,
    ]):
        parser.error("At least one field must be provided to update.")

    recurring = None
    recurrence = None
    if args.recurring is not None:
        recurring = args.recurring != "none"
        recurrence = args.recurring if recurring else None

    schedule = schedule_manager.update_schedule(
        schedule_id=args.id,
        title=args.title,
        description=args.description,
        prompt=args.prompt,
        run_at=args.run_at,
        recurring=recurring,
        recurrence=recurrence,
    )
    print(json.dumps(schedule, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
