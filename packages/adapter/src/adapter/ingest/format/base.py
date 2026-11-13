"""FormatSource Basisklasse.

Spec reference: EE-02-F1-US2 FormatSource Abstraktion.

AC: Extrahiert Rohdaten aus Payload, kennt kein Protokoll.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class FormatSource(ABC):
    """Abstraktes Payload-Format — payload-strukturzuständig, protokoll-agnostisch.

    parse() returns either a dict (legacy MQTT/JSON formats) or a list of
    RawSignalSample (EE-06 Modbus). The contract is intentionally Any until
    EE-02-F1 is updated to cover both shapes uniformly.
    """

    @abstractmethod
    def parse(self, raw: bytes) -> Any: ...
