from __future__ import annotations

import logging
from collections import deque
from dataclasses import asdict
from datetime import date, datetime, timedelta
from statistics import mean
from uuid import uuid4

from .cloud import CloudClient, CloudUnavailableError, IdentifyResult
from .config import FeederConfig
from .hardware import Camera, DeviceController, MotorJamError, PresenceSensor
from .models import DailyIntake, FeedingSession, TriggerType
from .storage import DailyIntakeStore, SessionJsonlStore


class FeederController:
    def __init__(
        self,
        config: FeederConfig,
        device: DeviceController,
        presence_sensor: PresenceSensor,
        camera: Camera,
        cloud: CloudClient,
        session_store: SessionJsonlStore | None = None,
        intake_store: DailyIntakeStore | None = None,
        logger: logging.Logger | None = None,
    ):
        self.config = config
        self.device = device
        self.presence_sensor = presence_sensor
        self.camera = camera
        self.cloud = cloud
        self.session_store = session_store
        self.intake_store = intake_store
        self.logger = logger or logging.getLogger("cat_feeder")

        self.cat_profiles = self.config.cat_map()
        self.current_date: date | None = None
        self.daily_intake: dict[str, DailyIntake] = {}

        self.current_session: FeedingSession | None = None
        self.session_history: list[FeedingSession] = []
        self.alerts: list[dict[str, str]] = []

        self.cloud_available = True
        self._cloud_retry_after: datetime | None = None

        self._schedule_marks: set[str] = set()
        self._prediction_window: deque[IdentifyResult] = deque(maxlen=self.config.vote_window_seconds)
        self._last_identification_at: datetime | None = None
        self._no_cat_since: datetime | None = None
        self._last_bowl_weight = self._bowl_weight()

    def tick(self, now: datetime) -> None:
        self._ensure_day(now.date())

        schedule_due = self._is_schedule_due(now)
        cat_present = self.presence_sensor.cat_present()
        bowl_weight = self._bowl_weight()

        if self.current_session is None:
            if schedule_due:
                self._start_session(now, "schedule")
                grams = (
                    self.config.scheduled_dispense_g
                    if self.cloud_available
                    else self.config.min_fallback_grams
                )
                moved = self._dispense_with_guard(grams, now)
                if moved is None:
                    self._last_bowl_weight = self._bowl_weight()
                    return
                self.current_session.dispensed_g += moved
                bowl_weight = self._bowl_weight()
            elif cat_present:
                self._start_session(now, "proximity")
                if bowl_weight <= self.config.leftover_threshold_g:
                    moved = self._dispense_with_guard(self.config.proximity_dispense_g, now)
                    if moved is None:
                        self._last_bowl_weight = self._bowl_weight()
                        return
                    self.current_session.dispensed_g += moved
                    bowl_weight = self._bowl_weight()
                else:
                    self.current_session.events.append("session_started_with_existing_food")

        if self.current_session is None:
            self._last_bowl_weight = bowl_weight
            return

        if cat_present:
            self._no_cat_since = None
            self._run_identification(now)
        else:
            if self._no_cat_since is None:
                self._no_cat_since = now

        bowl_weight = self._bowl_weight()
        delta = max(0.0, self._last_bowl_weight - bowl_weight)
        if delta > 0:
            self.current_session.consumed_g += delta
            if self.current_session.identified_cat:
                self.daily_intake[self.current_session.identified_cat].consumed_g += delta
                self._persist_intake()

        if (
            not cat_present
            and self._no_cat_since is not None
            and (now - self._no_cat_since).total_seconds() >= self.config.no_cat_timeout_sec
            and bowl_weight > self.config.leftover_threshold_g
        ):
            self._retract_remaining(now, "idle_timeout_retract")
            self._last_bowl_weight = self._bowl_weight()
            return

        if self._should_retract_for_target(bowl_weight):
            self._retract_remaining(now, "target_reached_retract")
            self._last_bowl_weight = self._bowl_weight()
            return

        if bowl_weight <= self.config.leftover_threshold_g and not cat_present:
            self._finish_session(now, "completed_empty")

        self._last_bowl_weight = self._bowl_weight()

    def get_state(self) -> dict[str, object]:
        session_payload = self.current_session.as_log_payload() if self.current_session else None
        return {
            "device": self.device.get_state(),
            "cloud_available": self.cloud_available,
            "current_session": session_payload,
            "daily_intake": {cat_id: intake.consumed_g for cat_id, intake in self.daily_intake.items()},
            "alerts": list(self.alerts),
        }

    def _ensure_day(self, today: date) -> None:
        if self.current_date == today:
            return

        self.current_date = today
        self._schedule_marks = set()

        loaded = self.intake_store.load(today) if self.intake_store else {}
        self.daily_intake = {
            cat_id: loaded.get(cat_id, DailyIntake(cat_id=cat_id, date=today, consumed_g=0.0))
            for cat_id in self.cat_profiles
        }

    def _is_schedule_due(self, now: datetime) -> bool:
        hhmm = now.strftime("%H:%M")
        if hhmm not in self.config.feed_times:
            return False
        key = f"{now.date().isoformat()}|{hhmm}"
        if key in self._schedule_marks:
            return False
        self._schedule_marks.add(key)
        return True

    def _start_session(self, now: datetime, trigger_type: TriggerType) -> None:
        self.current_session = FeedingSession(
            session_id=str(uuid4()),
            start_ts=now,
            trigger_type=trigger_type,
        )
        self._prediction_window.clear()
        self._last_identification_at = None
        self._no_cat_since = None
        self.logger.info("session_start trigger=%s id=%s", trigger_type, self.current_session.session_id)

    def _finish_session(self, now: datetime, status: str) -> None:
        if self.current_session is None:
            return

        self.current_session.status = status
        self.current_session.end_ts = now
        payload = self.current_session.as_log_payload()

        try:
            self.cloud.log_session(payload)
        except CloudUnavailableError:
            self.current_session.events.append("cloud_log_unavailable")

        if self.session_store:
            self.session_store.append(self.current_session)

        self.session_history.append(self.current_session)
        self.logger.info("session_end status=%s id=%s", status, self.current_session.session_id)
        self.current_session = None
        self._prediction_window.clear()
        self._last_identification_at = None
        self._no_cat_since = None

    def _run_identification(self, now: datetime) -> None:
        if not self._identify_due(now):
            return
        if not self._cloud_allowed(now):
            return

        try:
            image = self.camera.capture_frame()
            result = self.cloud.identify(image, self.config.device_id)
            self.cloud_available = True
            self._cloud_retry_after = None
        except CloudUnavailableError:
            self.cloud_available = False
            self._cloud_retry_after = now + timedelta(seconds=self.config.cloud_retry_interval_sec)
            if self.current_session:
                self.current_session.events.append("cloud_unavailable")
            self._last_identification_at = now
            return

        self._last_identification_at = now
        self._prediction_window.append(result)
        if self.current_session:
            self.current_session.predictions.append((result.cat_id, result.confidence))

        by_cat: dict[str, list[float]] = {}
        for item in self._prediction_window:
            by_cat.setdefault(item.cat_id, []).append(item.confidence)

        winner = max(by_cat.items(), key=lambda kv: (len(kv[1]), mean(kv[1])))
        winner_cat, confidences = winner
        winner_conf = mean(confidences)

        if winner_conf >= self.config.confidence_threshold and self.current_session:
            self.current_session.identified_cat = winner_cat
            self.current_session.confidence = winner_conf

    def _should_retract_for_target(self, bowl_weight: float) -> bool:
        if bowl_weight <= self.config.leftover_threshold_g:
            return False
        if not self.cloud_available:
            return False
        if self.current_session is None:
            return False
        cat_id = self.current_session.identified_cat
        if not cat_id or cat_id not in self.cat_profiles:
            return False
        if self.current_session.confidence < self.config.confidence_threshold:
            return False
        target = self.cat_profiles[cat_id].daily_target_g
        return self.daily_intake[cat_id].consumed_g >= target

    def _retract_remaining(self, now: datetime, status: str) -> None:
        if self.current_session is None:
            return

        remaining = self._bowl_weight()
        if remaining <= 0:
            self._finish_session(now, status)
            return

        moved = self._retract_with_guard(remaining, now)
        if moved is None:
            return

        self.current_session.returned_g += moved
        self._finish_session(now, status)

    def _dispense_with_guard(self, grams: float, now: datetime) -> float | None:
        try:
            moved = self.device.dispense(grams)
        except MotorJamError as exc:
            self._handle_motor_jam(now, str(exc))
            return None

        if grams > 0 and moved < self.config.jam_min_moved_g:
            self._handle_motor_jam(now, "Dispense commanded but bowl weight unchanged")
            return None
        return moved

    def _retract_with_guard(self, grams: float, now: datetime) -> float | None:
        try:
            moved = self.device.retract(grams)
        except MotorJamError as exc:
            self._handle_motor_jam(now, str(exc))
            return None

        if grams > self.config.leftover_threshold_g and moved < self.config.jam_min_moved_g:
            self._handle_motor_jam(now, "Retract commanded but bowl weight unchanged")
            return None
        return moved

    def _handle_motor_jam(self, now: datetime, reason: str) -> None:
        self.device.stop_all()
        alert = {"timestamp": now.isoformat(), "type": "motor_jam", "reason": reason}
        self.alerts.append(alert)

        if self.current_session:
            self.current_session.events.append(f"motor_jam:{reason}")
            self._finish_session(now, "error_jam")

    def _identify_due(self, now: datetime) -> bool:
        if self._last_identification_at is None:
            return True
        return (
            now - self._last_identification_at
        ).total_seconds() >= self.config.identification_interval_sec

    def _cloud_allowed(self, now: datetime) -> bool:
        if self.cloud_available:
            return True
        if self._cloud_retry_after is None:
            return False
        return now >= self._cloud_retry_after

    def _bowl_weight(self) -> float:
        return float(self.device.get_state().get("bowl_weight_g", 0.0))

    def _persist_intake(self) -> None:
        if self.intake_store and self.current_date:
            self.intake_store.save(self.current_date, self.daily_intake.values())

    def debug_snapshot(self) -> dict[str, object]:
        return {
            "config": asdict(self.config),
            "state": self.get_state(),
            "session_history_size": len(self.session_history),
        }


