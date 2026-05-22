#!/usr/bin/env python3
import argparse
import json
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from schedule_manager import schedule_manager  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Add a ClaudeBridge schedule.")
    parser.add_argument("--title", required=True, help="Schedule title")
    parser.add_argument("--description", default="", help="Schedule description")
    parser.add_argument("--prompt", required=True, help="Prompt to send when due")
    parser.add_argument("--run-at", required=True, help="Run time, e.g. '2026-05-04 22:30'")
    parser.add_argument(
        "--recurring",
        choices=["daily", "hourly", "weekly"],
        help="Repeat interval. Omit for a one-time schedule.",
    )
    args = parser.parse_args()

    schedule = schedule_manager.add_schedule(
        title=args.title,
        description=args.description,
        prompt=args.prompt,
        run_at=args.run_at,
        recurring=bool(args.recurring),
        recurrence=args.recurring,
    )
    print(json.dumps(schedule, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
