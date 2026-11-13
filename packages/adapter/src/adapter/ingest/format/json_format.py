# adapter/ingest/format/json_format.py

"""Generisches JSON-Format."""

from __future__ import annotations

import json
from typing import Any

from adapter.ingest.format.base import FormatSource


class JsonFormat(FormatSource):
    def parse(self, raw: bytes) -> dict[str, Any]:
        return json.loads(raw.decode("utf-8"))
