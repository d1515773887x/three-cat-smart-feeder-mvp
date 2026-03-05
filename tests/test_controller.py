from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cat_feeder.cloud import CloudUnavailableError, IdentifyResult, ScriptedCloudClient
from cat_feeder.config import FeederConfig
from cat_feeder.controller import FeederController
from cat_feeder.hardware import DummyCamera, SequencePresenceSensor, SimulatedFeederDevice
from cat_feeder.models import CatProfile


def make_config(
    *,
    feed_time: str,
    cow_target: float = 45.0,
    calico_target: float = 55.0,
    blue_target: float = 50.0,
    no_cat_timeout_sec: int = 120,
    scheduled_dispense_g: float = 20.0,
    min_fallback_grams: float = 8.0,
) -> FeederConfig:
    return FeederConfig(
        feed_times=(feed_time,),
        no_cat_timeout_sec=no_cat_timeout_sec,
        scheduled_dispense_g=scheduled_dispense_g,
        min_fallback_grams=min_fallback_grams,
        cats=(
            CatProfile(id="cow", name="奶牛", daily_target_g=cow_target),
            CatProfile(id="calico", name="三花", daily_target_g=calico_target),
            CatProfile(id="blue", name="蓝猫", daily_target_g=blue_target),
        ),
    )


class FeederControllerTests(unittest.TestCase):
    def test_target_reached_triggers_retract(self) -> None:
        start = datetime(2026, 3, 5, 7, 0, 0)
        config = make_config(feed_time="07:00", cow_target=5.0)
        device = SimulatedFeederDevice()
        sensor = SequencePresenceSensor(sequence=[True] * 20, default=True)
        camera = DummyCamera()
        cloud = ScriptedCloudClient([IdentifyResult("cow", 0.95)] * 20)

        controller = FeederController(config, device, sensor, camera, cloud)

        controller.tick(start)
        for sec in range(1, 15):
            device.consume_external(2.0)
            controller.tick(start + timedelta(seconds=sec))
            if controller.session_history:
                break

        self.assertTrue(controller.session_history)
        session = controller.session_history[-1]
        self.assertEqual(session.status, "target_reached_retract")
        self.assertGreater(session.returned_g, 0)

    def test_under_target_does_not_retract(self) -> None:
        start = datetime(2026, 3, 5, 7, 0, 0)
        config = make_config(feed_time="07:00", cow_target=100.0)
        device = SimulatedFeederDevice()
        sensor = SequencePresenceSensor(sequence=[True] * 10, default=True)
        camera = DummyCamera()
        cloud = ScriptedCloudClient([IdentifyResult("cow", 0.96)] * 10)

        controller = FeederController(config, device, sensor, camera, cloud)

        controller.tick(start)
        for sec in range(1, 6):
            device.consume_external(2.0)
            controller.tick(start + timedelta(seconds=sec))

        self.assertIsNotNone(controller.current_session)
        self.assertAlmostEqual(controller.current_session.returned_g, 0.0)
        self.assertFalse(any(s.status == "target_reached_retract" for s in controller.session_history))

    def test_no_cat_timeout_triggers_retract(self) -> None:
        start = datetime(2026, 3, 5, 7, 0, 0)
        config = make_config(feed_time="07:00", no_cat_timeout_sec=5)
        device = SimulatedFeederDevice()
        sensor = SequencePresenceSensor(sequence=[False] * 10, default=False)
        camera = DummyCamera()
        cloud = ScriptedCloudClient([])

        controller = FeederController(config, device, sensor, camera, cloud)

        controller.tick(start)
        controller.tick(start + timedelta(seconds=6))

        self.assertTrue(controller.session_history)
        session = controller.session_history[-1]
        self.assertEqual(session.status, "idle_timeout_retract")
        self.assertGreaterEqual(session.returned_g, 19.5)

    def test_cloud_outage_uses_fallback_portion(self) -> None:
        start = datetime(2026, 3, 5, 7, 0, 0)
        config = make_config(
            feed_time="07:00",
            cow_target=1.0,
            scheduled_dispense_g=20.0,
            min_fallback_grams=8.0,
        )
        device = SimulatedFeederDevice()
        sensor = SequencePresenceSensor(sequence=[True] * 10, default=True)
        camera = DummyCamera()
        cloud = ScriptedCloudClient([CloudUnavailableError("network down")])

        controller = FeederController(config, device, sensor, camera, cloud)
        controller.cloud_available = False
        controller._cloud_retry_after = start + timedelta(minutes=10)

        controller.tick(start)
        self.assertIsNotNone(controller.current_session)
        self.assertAlmostEqual(controller.current_session.dispensed_g, 8.0)

        for sec in range(1, 5):
            device.consume_external(1.0)
            controller.tick(start + timedelta(seconds=sec))

        self.assertFalse(any(s.status == "target_reached_retract" for s in controller.session_history))
        self.assertTrue(all(v.consumed_g == 0.0 for v in controller.daily_intake.values()))

    def test_motor_jam_stops_device_and_sets_alert(self) -> None:
        start = datetime(2026, 3, 5, 7, 0, 0)
        config = make_config(feed_time="07:00", cow_target=2.0)
        device = SimulatedFeederDevice(jam_on_retract=True)
        sensor = SequencePresenceSensor(sequence=[True] * 20, default=True)
        camera = DummyCamera()
        cloud = ScriptedCloudClient([IdentifyResult("cow", 0.96)] * 20)

        controller = FeederController(config, device, sensor, camera, cloud)

        controller.tick(start)
        for sec in range(1, 10):
            device.consume_external(2.0)
            controller.tick(start + timedelta(seconds=sec))
            if controller.session_history:
                break

        self.assertTrue(controller.session_history)
        session = controller.session_history[-1]
        self.assertEqual(session.status, "error_jam")
        self.assertTrue(device.stopped)
        self.assertTrue(controller.alerts)


if __name__ == "__main__":
    unittest.main()
