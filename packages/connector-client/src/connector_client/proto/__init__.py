"""Protobuf-generierte Typen für K3 Wire-Format (EE-08-F1).

Re-Export der Top-Level-Symbole aus dem generierten edm_message_pb2-Modul,
damit `from connector_client.proto import AdapterReport, EDMEvent, Sample` funktioniert.
"""

from connector_client.proto.edm_message_pb2 import (
    AdapterReport,
    EDMEvent,
    Sample,
)

__all__ = ["AdapterReport", "EDMEvent", "Sample"]
