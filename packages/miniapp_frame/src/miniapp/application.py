# miniapp_frame/src/miniapp/application.py

"""Application — sub-unit of a MiniApp with its own report identity.

Spec reference: EE-10-F4-US1 (Multi-Application-Pattern, Erstimplementierung).

3G §9 spannt für Use-Case-MiniApps (`type: uc_micro_app`) mehrere logische
"Applications" innerhalb einer einzelnen MiniApp auf. Jede Application
bekommt einen eigenen ``application_name`` (in MQTT user-properties, K3 §4.3)
und damit eine eigene ``sequence_number`` im ``ReportAssembler`` des
Connector Clients.

Die `MiniApp` selbst registriert sich beim ``AppRegistry`` (eine MiniApp = ein
Subscriber-Slot auf dem EventBus); intern routet ihr ``on_event()`` Events zu
den passenden Applications. Die Application-Objekte sind **keine** AppRegistry-
Einträge — sie existieren nur als Submit-Identität.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol


class ReportSubmitter(Protocol):
    """Vertrag des ConnectorClients aus Sicht der Application.

    Hält Application-übergreifend die Sequence-State (``ReportAssembler`` pro
    ``application_name``); siehe ``connector_client.client.ConnectorClient``.

    Tests injizieren in der Regel ein Mock, das die Calls aufzeichnet.
    """

    async def submit(self, application_name: str, events: Sequence[Any]) -> None: ...


class Application:
    """One report-identity slot inside a MiniApp.

    Encapsulates the ``application_name`` and delegates ``submit_events()`` to
    a ``ReportSubmitter`` (typically the ConnectorClient). The Application
    itself stays stateless wrt. sequence numbers — those live in the
    submitter, keyed by ``application_name``.
    """

    def __init__(self, application_name: str, submitter: ReportSubmitter) -> None:
        self._application_name = application_name
        self._submitter = submitter

    @property
    def application_name(self) -> str:
        return self._application_name

    async def submit_events(self, events: Sequence[Any]) -> None:
        """Push ``events`` to the submitter under this application_name.

        No-op when ``events`` is empty so callers can flush blindly without
        emitting empty reports (K3 §4.3 — zero-event reports are not
        meaningful for the receiving side).
        """
        if not events:
            return
        await self._submitter.submit(self._application_name, list(events))
