import pytest
from core.events import EDMEvent, EventSubscription
from core.models import AppCoreConfig, AppManifest, AppReportConfig, AppSubscription
from miniapp import AppRegistry, MiniApp


def test_miniapp_without_application_name_raises() -> None:
    with pytest.raises(AttributeError):

        class BadApp(MiniApp):
            async def on_event(self, event: EDMEvent) -> None: ...


def test_duplicate_app_registration_raises() -> None:
    class AppA(MiniApp):
        APPLICATION_NAME = "foo"

        async def on_event(self, event: EDMEvent) -> None: ...

    reg = AppRegistry()
    reg.register(AppA())
    with pytest.raises(ValueError, match="Duplicate"):
        reg.register(AppA())


def test_get_subscriptions_default_returns_empty_when_unbound() -> None:
    """EE-03-F5: Default-Impl gibt [] zurück, wenn kein Manifest gebunden."""

    class AppX(MiniApp):
        APPLICATION_NAME = "x"

        async def on_event(self, event: EDMEvent) -> None: ...

    assert AppX().get_subscriptions() == []


def test_get_subscriptions_default_reads_from_manifest() -> None:
    """EE-03-F5: nach `bind_manifest()` liefert Default-Impl die YAML-Subscriptions."""

    class AppY(MiniApp):
        APPLICATION_NAME = "y"

        async def on_event(self, event: EDMEvent) -> None: ...

    manifest = AppManifest(
        app=AppCoreConfig(name="y", version="0.1.0", type="mini_app"),
        subscriptions=[AppSubscription(event_name="VoltageMeasured", field="voltageL1")],
        report=AppReportConfig(application_name="y"),
    )
    app = AppY()
    app.bind_manifest(manifest)
    subs = app.get_subscriptions()
    assert subs == [EventSubscription(event_name="VoltageMeasured")]


def test_get_subscriptions_override_rejected_at_registration() -> None:
    """EE-03-F5 AC2: App, die `get_subscriptions` überschreibt, darf nicht registrieren."""

    class BadOverride(MiniApp):
        APPLICATION_NAME = "bad"

        def get_subscriptions(self) -> list[EventSubscription]:
            return []

        async def on_event(self, event: EDMEvent) -> None: ...

    reg = AppRegistry()
    with pytest.raises(ValueError, match="EE-03-F5"):
        reg.register(BadOverride())


def test_miniapp_satisfies_protocol() -> None:
    """Strukturelle Kompatibilität zu core.events.MiniApp Protocol."""
    from core.events import MiniApp as MiniAppProto

    class AppZ(MiniApp):
        APPLICATION_NAME = "z"

        async def on_event(self, event: EDMEvent) -> None: ...

    app = AppZ()
    assert isinstance(app, MiniAppProto)
    assert app.name == "z"
    assert app.subscriptions == []
