"""HTTP Poll Transport.

Migration aus altem `sdk/hardware/http_source.py`.
"""

from __future__ import annotations

from adapter.ingest.transport.base import TransportSource


class HttpTransport(TransportSource):
    def __init__(self, base_url: str, endpoints: dict[str, str], poll_interval_sec: int) -> None:
        self._base_url = base_url
        self._endpoints = endpoints
        self._poll_interval = poll_interval_sec
        raise NotImplementedError
