"""EDM-OT-JSON Format.

Migration aus altem `sdk/hardware/ot_json_mqtt_source.py` (Format-Teil).
"""

from __future__ import annotations

import json
from typing import Any

from adapter.ingest.format.base import FormatSource


class OtJsonFormat(FormatSource):
    def parse(self, raw: bytes) -> dict[str, Any]:
        payload: dict[str, Any] = json.loads(raw.decode("utf-8"))
        return payload
