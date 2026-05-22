#!/usr/bin/env python3
import json
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEDULE_DIR = os.path.join(BASE_DIR, "schedules")
ACTIVE_FILE = os.path.join(SCHEDULE_DIR, "active.json")
EXECUTED_FILE = os.path.join(SCHEDULE_DIR, "executed.json")


class ScheduleManager:
    """JSON-backed schedule storage."""

    def __init__(self, active_file: str = ACTIVE_FILE, executed_file: str = EXECUTED_FILE):
        self.active_file = active_file
        self.executed_file = executed_file
        self._ensure_files()

    def _ensure_files(self) -> None:
        os.makedirs(os.path.dirname(self.active_file), exist_ok=True)
        for path in (self.active_file, self.executed_file):
            if not os.path.exists(path):
                self._write_json(path, [])

    def _read_json(self, path: str) -> List[Dict[str, Any]]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict) and isinstance(data.get("schedules"), list):
            return [item for item in data["schedules"] if isinstance(item, dict)]
        return []

    def _write_json(self, path: str, data: List[Dict[str, Any]]) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp_path = f"{path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(temp_path, path)

    def _parse_run_at(self, value: str) -> datetime:
        raw_value = value.strip()
        if raw_value.endswith("Z"):
            raw_value = raw_value[:-1] + "+00:00"

        for parser in (
            lambda text: datetime.fromisoformat(text),
            lambda text: datetime.strptime(text, "%Y-%m-%d %H:%M:%S"),
            lambda text: datetime.strptime(text, "%Y-%m-%d %H:%M"),
        ):
            try:
                return parser(raw_value)
            except ValueError:
                continue

        raise ValueError(f"Invalid run_at format: {value}")

    def _serialize_run_at(self, value: datetime) -> str:
        if value.second or value.microsecond:
            return value.replace(microsecond=0).isoformat(sep=" ")
        return value.replace(microsecond=0).isoformat(sep=" ", timespec="minutes")

    def _next_run_at(self, schedule: Dict[str, Any], now: datetime) -> str:
        recurrence = str(schedule.get("recurrence") or "daily").lower()
        current = self._parse_run_at(str(schedule["run_at"]))
        if current.tzinfo is not None and now.tzinfo is None:
            now = datetime.now(current.tzinfo)

        if recurrence == "hourly":
            delta = timedelta(hours=1)
        elif recurrence == "weekly":
            delta = timedelta(days=7)
        else:
            delta = timedelta(days=1)

        while current <= now:
            current += delta
        return self._serialize_run_at(current)

    def list_active(self) -> List[Dict[str, Any]]:
        schedules = [
            item for item in self._read_json(self.active_file)
            if not item.get("executed", False)
        ]
        return sorted(schedules, key=lambda item: str(item.get("run_at", "")))

    def due_schedules(self, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
        now = now or datetime.now()
        due = []
        for schedule in self.list_active():
            run_at = schedule.get("run_at")
            if not run_at:
                continue
            try:
                parsed = self._parse_run_at(str(run_at))
            except ValueError:
                continue

            compare_now = now
            if parsed.tzinfo is not None:
                compare_now = datetime.now(parsed.tzinfo)
            if parsed <= compare_now:
                due.append(schedule)
        return due

    def add_schedule(
        self,
        title: str,
        prompt: str,
        run_at: str,
        description: str = "",
        recurring: bool = False,
        recurrence: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._parse_run_at(run_at)
        active = self._read_json(self.active_file)
        executed = self._read_json(self.executed_file)
        existing_ids = {
            str(item.get("id"))
            for item in active + executed
            if item.get("id")
        }
        new_id = str(uuid.uuid4())
        while new_id in existing_ids:
            new_id = str(uuid.uuid4())

        schedule = {
            "id": new_id,
            "title": title,
            "description": description,
            "prompt": prompt,
            "run_at": run_at,
            "executed": False,
            "recurring": recurring,
            "recurrence": recurrence if recurring else None,
        }
        active.append(schedule)
        self._write_json(self.active_file, active)
        return schedule

    def update_schedule(
        self,
        schedule_id: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        prompt: Optional[str] = None,
        run_at: Optional[str] = None,
        recurring: Optional[bool] = None,
        recurrence: Optional[str] = None,
    ) -> Dict[str, Any]:
        active = self._read_json(self.active_file)

        for schedule in active:
            if str(schedule.get("id")) != str(schedule_id):
                continue

            if run_at is not None:
                self._parse_run_at(run_at)
                schedule["run_at"] = run_at
            if title is not None:
                schedule["title"] = title
            if description is not None:
                schedule["description"] = description
            if prompt is not None:
                schedule["prompt"] = prompt
            if recurring is not None:
                schedule["recurring"] = recurring
                schedule["recurrence"] = recurrence if recurring else None

            self._write_json(self.active_file, active)
            return schedule

        raise ValueError(f"Active schedule not found: {schedule_id}")

    def delete_schedule(self, schedule_id: str) -> Dict[str, Any]:
        active = self._read_json(self.active_file)

        for index, schedule in enumerate(active):
            if str(schedule.get("id")) == str(schedule_id):
                self._write_json(self.active_file, active[:index] + active[index + 1:])
                return schedule

        executed = self._read_json(self.executed_file)
        for index, schedule in enumerate(executed):
            if str(schedule.get("id")) == str(schedule_id):
                self._write_json(self.executed_file, executed[:index] + executed[index + 1:])
                return schedule

        raise ValueError(f"Schedule not found: {schedule_id}")

    def mark_executed(self, schedule_id: str, executed_at: Optional[datetime] = None) -> None:
        executed_at = executed_at or datetime.now()
        active = self._read_json(self.active_file)
        executed = self._read_json(self.executed_file)
        remaining = []

        for schedule in active:
            if str(schedule.get("id")) != str(schedule_id):
                remaining.append(schedule)
                continue

            if schedule.get("recurring", False):
                schedule["run_at"] = self._next_run_at(schedule, executed_at)
                schedule["executed"] = False
                remaining.append(schedule)
            else:
                schedule["executed"] = True
                schedule["executed_at"] = self._serialize_run_at(executed_at)
                executed.append(schedule)

        self._write_json(self.active_file, remaining)
        self._write_json(self.executed_file, executed)


schedule_manager = ScheduleManager()
