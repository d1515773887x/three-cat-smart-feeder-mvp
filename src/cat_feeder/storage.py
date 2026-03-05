from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Iterable

from .models import DailyIntake, FeedingSession


class SessionJsonlStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, session: FeedingSession) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(session.as_log_payload(), ensure_ascii=False) + "\n")


class DailyIntakeStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self, on_date: date) -> dict[str, DailyIntake]:
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if raw.get("date") != on_date.isoformat():
            return {}
        result: dict[str, DailyIntake] = {}
        for row in raw.get("items", []):
            result[row["cat_id"]] = DailyIntake(
                cat_id=row["cat_id"],
                date=on_date,
                consumed_g=float(row["consumed_g"]),
            )
        return result

    def save(self, on_date: date, items: Iterable[DailyIntake]) -> None:
        payload = {
            "date": on_date.isoformat(),
            "items": [asdict(item) | {"date": item.date.isoformat()} for item in items],
        }
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
