from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime
from pathlib import Path

from .cloud import HttpCloudClient
from .config import FeederConfig
from .controller import FeederController
from .hardware import DummyCamera, SequencePresenceSensor, SimulatedFeederDevice
from .storage import DailyIntakeStore, SessionJsonlStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Three-cat smart feeder MVP service")
    parser.add_argument("--config", default="configs/default_config.json", help="Config file path")
    parser.add_argument("--cloud-url", default="http://127.0.0.1:8000", help="Cloud API base URL")
    parser.add_argument("--tick", type=float, default=1.0, help="Tick interval seconds")
    parser.add_argument("--dry-run", action="store_true", help="Run one tick and print state")
    parser.add_argument("--log-dir", default="runtime", help="Directory for local logs")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = FeederConfig.from_file(args.config)

    # Replace simulated classes with real hardware adapters on board deployment.
    device = SimulatedFeederDevice()
    sensor = SequencePresenceSensor(sequence=[], default=False)
    camera = DummyCamera()
    cloud = HttpCloudClient(base_url=args.cloud_url)

    log_dir = Path(args.log_dir)
    controller = FeederController(
        config=config,
        device=device,
        presence_sensor=sensor,
        camera=camera,
        cloud=cloud,
        session_store=SessionJsonlStore(log_dir / "sessions.jsonl"),
        intake_store=DailyIntakeStore(log_dir / "intake.json"),
    )

    if args.dry_run:
        controller.tick(datetime.now())
        print(controller.get_state())
        return

    while True:
        controller.tick(datetime.now())
        time.sleep(args.tick)


if __name__ == "__main__":
    main()
