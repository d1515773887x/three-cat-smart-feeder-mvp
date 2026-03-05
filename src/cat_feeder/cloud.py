from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any, Protocol
from urllib import error, request


class CloudUnavailableError(RuntimeError):
    """Raised when cloud API is unavailable."""


@dataclass
class IdentifyResult:
    cat_id: str
    confidence: float
    model_version: str = "unknown"


class CloudClient(Protocol):
    def identify(self, image_bytes: bytes, device_id: str) -> IdentifyResult:
        ...

    def log_session(self, payload: dict[str, Any]) -> None:
        ...


@dataclass
class HttpCloudClient:
    base_url: str
    timeout_sec: float = 4.0

    def identify(self, image_bytes: bytes, device_id: str) -> IdentifyResult:
        payload = {
            "device_id": device_id,
            "image_base64": base64.b64encode(image_bytes).decode("ascii"),
        }
        response_data = self._post_json("/identify", payload)
        return IdentifyResult(
            cat_id=str(response_data["cat_id"]),
            confidence=float(response_data["confidence"]),
            model_version=str(response_data.get("model_version", "unknown")),
        )

    def log_session(self, payload: dict[str, Any]) -> None:
        self._post_json("/session/log", payload)

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        req = request.Request(
            f"{self.base_url.rstrip('/')}{path}",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with request.urlopen(req, timeout=self.timeout_sec) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (error.HTTPError, error.URLError, TimeoutError) as exc:
            raise CloudUnavailableError(str(exc)) from exc


class ScriptedCloudClient:
    """Predictable test client. Pass IdentifyResult or Exception objects in sequence."""

    def __init__(self, responses: list[IdentifyResult | Exception]):
        self._responses = list(responses)
        self.logged_sessions: list[dict[str, Any]] = []

    def identify(self, image_bytes: bytes, device_id: str) -> IdentifyResult:
        if not self._responses:
            return IdentifyResult(cat_id="unknown", confidence=0.0, model_version="scripted")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def log_session(self, payload: dict[str, Any]) -> None:
        self.logged_sessions.append(payload)
