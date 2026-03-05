from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .models import CatProfile


@dataclass
class FeederConfig:
    device_id: str = "feeder-001"
    feed_times: tuple[str, ...] = ("07:00", "12:30", "19:00")
    scheduled_dispense_g: float = 20.0
    proximity_dispense_g: float = 10.0
    min_fallback_grams: float = 8.0
    no_cat_timeout_sec: int = 120
    leftover_threshold_g: float = 3.0
    confidence_threshold: float = 0.85
    vote_window_seconds: int = 5
    identification_interval_sec: int = 1
    cloud_retry_interval_sec: int = 30
    jam_min_moved_g: float = 0.5
    return_mode: str = "hopper"
    cats: tuple[CatProfile, ...] = field(
        default_factory=lambda: (
            CatProfile(id="cow", name="奶牛", daily_target_g=45.0),
            CatProfile(id="calico", name="三花", daily_target_g=55.0),
            CatProfile(id="blue", name="蓝猫", daily_target_g=50.0),
        )
    )

    @classmethod
    def from_file(cls, path: str | Path) -> "FeederConfig":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        cats = tuple(CatProfile(**item) for item in data.get("cats", []))
        config = cls(
            device_id=data.get("device_id", "feeder-001"),
            feed_times=tuple(data.get("feed_times", ["07:00", "12:30", "19:00"])),
            scheduled_dispense_g=float(data.get("scheduled_dispense_g", 20.0)),
            proximity_dispense_g=float(data.get("proximity_dispense_g", 10.0)),
            min_fallback_grams=float(data.get("min_fallback_grams", 8.0)),
            no_cat_timeout_sec=int(data.get("no_cat_timeout_sec", 120)),
            leftover_threshold_g=float(data.get("leftover_threshold_g", 3.0)),
            confidence_threshold=float(data.get("confidence_threshold", 0.85)),
            vote_window_seconds=int(data.get("vote_window_seconds", 5)),
            identification_interval_sec=int(data.get("identification_interval_sec", 1)),
            cloud_retry_interval_sec=int(data.get("cloud_retry_interval_sec", 30)),
            jam_min_moved_g=float(data.get("jam_min_moved_g", 0.5)),
            return_mode=str(data.get("return_mode", "hopper")),
            cats=cats if cats else cls().cats,
        )
        return config

    def cat_map(self) -> dict[str, CatProfile]:
        return {cat.id: cat for cat in self.cats}
