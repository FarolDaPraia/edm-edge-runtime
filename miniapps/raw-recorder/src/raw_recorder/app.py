"""Raw Data Recorder Mini-App.

Spec reference: EE-01-F3 Raw Data Recorder Mini-App.

AC:
- AC1: Abonniert alle Signale (kein Filter)
- AC2: Sammelt im RAM, Parquet (zstd) am Chunk-Ende
- AC3: Dateiname `raw_<ISO8601>.parq`
- AC4: `.ok`-Marker nach fsync
- AC5: Unvollständige Chunks beim Start verwerfen
- AC6: Ring-Buffer
- AC7: Chunk-Interval + Retention konfigurierbar
"""

from __future__ import annotations

from pathlib import Path

from core.events import EDMEvent
from miniapp import MiniApp


class RawDataRecorder(MiniApp):
    APPLICATION_NAME = "raw_data_recorder"

    def __init__(
        self,
        chunk_dir: Path,
        chunk_interval_seconds: int = 60,
        retention_gb: int = 10,
    ) -> None:
        self._chunk_dir = chunk_dir
        self._chunk_interval = chunk_interval_seconds
        self._retention_gb = retention_gb
        raise NotImplementedError  # EE-01-F3-US1..US4 ausstehend

    async def on_event(self, event: EDMEvent) -> None:
        raise NotImplementedError  # EE-01-F3-US1
