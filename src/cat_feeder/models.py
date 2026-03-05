from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Literal

TriggerType = Literal["schedule", "proximity"]


@dataclass(frozen=True)
class CatProfile:
    id: str
    name: str
    daily_target_g: float


@dataclass
class DailyIntake:
    cat_id: str
    date: date
    consumed_g: float = 0.0


@dataclass
class FeedingSession:
    session_id: str
    start_ts: datetime
    trigger_type: TriggerType
    identified_cat: str | None = None
    confidence: float = 0.0
    dispensed_g: float = 0.0
    consumed_g: float = 0.0
    returned_g: float = 0.0
    status: str = "active"
    end_ts: datetime | None = None
    events: list[str] = field(default_factory=list)
    predictions: list[tuple[str, float]] = field(default_factory=list)

    def as_log_payload(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["start_ts"] = self.start_ts.isoformat()
        payload["end_ts"] = self.end_ts.isoformat() if self.end_ts else None
        return payload
