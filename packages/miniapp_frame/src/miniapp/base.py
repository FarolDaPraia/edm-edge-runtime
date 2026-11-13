# miniapp_frame/src/miniapp/base.py

"""MiniApp Basisklasse — strukturell kompatibel zu `core.events.MiniApp` Protocol.

Spec reference: EE-03-F1, EE-03-F5, EE-07-F2 (Naming-Kaskade), EE-10-F4-US1
(Multi-Application-Pattern).

ABC für konkrete MiniApp-Implementierungen. Strukturell-Kompatibilität zum
`MiniApp` Protocol (EventBus-Sicht) via `name`/`subscriptions` Properties.

- `APPLICATION_NAME` als Klassen-Konstante — Pflicht (Override-Detection in
  `AppRegistry`). Bei `uc_micro_app`-Pattern (EE-10-F4) ist dieser Name die
  MiniApp-Identität für den AppRegistry; die Report-Identitäten kommen aus
  ``register_application(...)``.
- `get_subscriptions()` Default-Impl liest aus dem an die App gebundenen
  Manifest; Override → Start-Fehler.
- `on_event(event)` async — Pflicht (ersetzt `on_signal` aus EE-01-Naming).
- `register_application(name, submitter)` (EE-10-F4-US1) — erstellt eine
  ``Application``-Instanz für eine zweite (oder n-te) Report-Identität.
  Eigene ``sequence_number``-Sequenz per ``application_name`` lebt im
  ``ReportSubmitter`` (typischerweise ConnectorClient).
- `on_command(command)` optional — Default wirft NotImplementedError.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from core.events import EDMEvent, EventSubscription
from core.models import AppCommand, AppManifest, CommandResult

from miniapp.application import Application, ReportSubmitter


class MiniApp(ABC):
    APPLICATION_NAME: ClassVar[str]

    _manifest: AppManifest | None = None

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        if not hasattr(cls, "APPLICATION_NAME"):
            raise AttributeError(f"{cls.__name__} muss APPLICATION_NAME setzen")

    def __init__(self) -> None:
        self._applications: dict[str, Application] = {}

    def bind_manifest(self, manifest: AppManifest) -> None:
        self._manifest = manifest

    def get_subscriptions(self) -> list[EventSubscription]:
        if self._manifest is None:
            return []
        return [EventSubscription(event_name=s.event_name) for s in self._manifest.subscriptions]

    @property
    def name(self) -> str:
        return self.APPLICATION_NAME

    @property
    def subscriptions(self) -> list[EventSubscription]:
        return self.get_subscriptions()

    def register_application(
        self, application_name: str, submitter: ReportSubmitter
    ) -> Application:
        """Register a sub-Application with its own report identity.

        Each ``application_name`` gets its own ``sequence_number``-sequence
        in the submitter (K3 §4.3-conform). Calling twice with the same name
        returns the existing instance — useful when a MiniApp's ``__init__``
        is re-run during tests.
        """
        existing = self._applications.get(application_name)
        if existing is not None:
            return existing
        app = Application(application_name=application_name, submitter=submitter)
        self._applications[application_name] = app
        return app

    def applications(self) -> list[Application]:
        return list(self._applications.values())

    @abstractmethod
    async def on_event(self, event: EDMEvent) -> None: ...

    async def submit_report(self, events: list[object]) -> None:
        raise NotImplementedError  # Delegation an Connector Client

    async def on_command(self, command: AppCommand) -> CommandResult:
        raise NotImplementedError  # EE-03-F1-US4 — optional
