#!/usr/bin/env python3
import argparse
import json
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from schedule_manager import schedule_manager  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete a ClaudeBridge schedule by UUID.")
    parser.add_argument("--id", required=True, help="Schedule UUID")
    args = parser.parse_args()

    schedule = schedule_manager.delete_schedule(args.id)
    print(json.dumps(schedule, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
