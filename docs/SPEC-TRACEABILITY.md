# Spec Traceability

Every module in this repository was built from a written specification:
**Epic → Feature → User Story → Acceptance Criteria**.

IDs follow the pattern `EE-<epic>-F<feature>-US<story>` (EE = Edge Epic).
Docstrings reference their story ("Spec reference: EE-07-F7-US1"), so each
class can be traced back to the requirement it implements. The specs
themselves are maintained outside this repository.

| Spec | Package / module |
|---|---|
| EE-01-F1 Signal Bus Core | superseded by EE-07-F2 (`packages/event-bus/src/event_bus/bus.py`) |
| EE-01-F2 Subscriber Registry | superseded by EE-07-F2 (`packages/event-bus/src/event_bus/registry.py`) |
| EE-01-F3 Raw Data Recorder | `miniapps/raw-recorder/src/raw_recorder/app.py` |
| EE-01-F4 On-Demand Upload | `miniapps/on-demand-upload/src/on_demand_upload/app.py` |
| EE-02-F1 Ingest Layer | `packages/adapter/src/adapter/ingest/{transport,format}/` |
| EE-02-F2 Ingress Buffer | `packages/adapter/src/adapter/buffer/ingress.py` |
| EE-02-F3 Normalize Layer | `packages/adapter/src/adapter/normalize/` |
| EE-02-F4 Behavior Layer | superseded by EE-07-F7 (`packages/adapter/src/adapter/behavior/`) |
| EE-02-F5 Drift Detection | `packages/adapter/src/adapter/monitoring/drift.py` |
| EE-03-F1 MiniApp Basisklasse | `packages/miniapp_frame/src/miniapp/base.py` |
| EE-03-F2 App Registry | `packages/miniapp_frame/src/miniapp/registry.py` |
| EE-03-F3 Command Dispatch | `packages/miniapp_frame/src/miniapp/commands.py` |
| EE-03-F4 app.yaml Governance | `packages/miniapp_frame/src/miniapp/governance.py` |
| EE-03-F5 MiniApp Interface Korrekturen | `packages/core/src/core/models/{adapter_report,manifest}.py`, `packages/miniapp_frame/src/miniapp/{base,registry}.py` |
| EE-04-F1 Report Assembly | superseded by EE-08-F3 (`packages/connector-client/src/connector_client/assembly.py` per-app refactor) |
| EE-04-F2 MQTT Transport | superseded by EE-08-F4 (`packages/connector-client/src/connector_client/transport.py` `IoTCoreTransport`) |
| EE-04-F3 Retry + DLQ | `packages/connector-client/src/connector_client/retry.py` (Skeleton, Post-MVP) |
| EE-04-F4 Command Topic | `packages/connector-client/src/connector_client/commands.py` (Skeleton, Post-MVP) |
| EE-06-F1 Modbus TCP Transport | `packages/adapter/src/adapter/ingest/transport/modbus_tcp.py` |
| EE-06-F2 Modbus FormatSource | `packages/adapter/src/adapter/ingest/format/modbus.py` |
| EE-06-F3 FSM + Reconnect | `packages/adapter/src/adapter/ingest/transport/modbus_tcp.py` (`ModbusTcpTransport.state`) |
| EE-06-F4 AdapterConfig + Factory | `packages/adapter/src/adapter/config.py`, `packages/adapter/src/adapter/ingest/factory.py` |
| EE-06-F5 Modbus Simulator Fixture | `packages/adapter/tests/fixtures/modbus_simulator.py` |
| EE-07-F1 bitShake Config + MappingEntry v2 Schema | `packages/adapter/src/adapter/config.py` (`MappingEntry`, `MappingSample`, `JsonSignalEntry`, `SignalEntry.unit`), `hw_adapters/bitShake/config.yaml` |
| EE-07-F2 EventBus + Naming-Kaskade | `packages/event-bus/`, `packages/core/src/core/events/` (`MiniApp` Protocol, `EventSubscription`, `EDMEvent`/`EDMCommand` aliases) |
| EE-07-F4 aiomqtt Transport | `packages/adapter/src/adapter/ingest/transport/mqtt.py` (`MqttTransport`, `MqttClientFactory` Protocol), `scripts/test_mqtt_transport.py` |
| EE-07-F5 Ingress Buffer received_at | `packages/adapter/src/adapter/buffer/ingress.py` |
| EE-07-F6 MappingEngine validate_self_consistency | `packages/adapter/src/adapter/normalize/mapping_engine.py`, `packages/core/src/core/signals/units.py` (`KNOWN_UNITS`) |
| EE-07-F7 BehaviorEngine + EventBuilder | `packages/adapter/src/adapter/behavior/{engine,event_builder}.py`, `packages/adapter/src/adapter/normalize/signal_registry.py` (`SignalValue`), `packages/core/src/core/behavior.py` (`LOW_FREQ_DELTA`), `packages/core/src/core/models/measurement.py` (`MeasurementEvent`, `Sample`) |
| EE-07-F3 AppRegistry Lifecycle | `packages/miniapp_frame/src/miniapp/registry.py` (`AppRegistry.register/enqueue/start/stop`, per-App-Queue + Consumer-Loop) |
| EE-07-F8 Wiring (apps_edge/main.py) | `miniapps/apps_edge/src/apps_edge/main.py` (Komposition + Lifecycle), `hw_adapters/bitShake/config.yaml` (Phase-Labels für Listen-Events) |
| EE-07-F9 bitShake Console Mini-App | `miniapps/bitshake-console/src/bitshake_console/app.py`, `miniapps/bitshake-console/app.yaml` (Doku-Artefakt) |
| EE-08-F1 Protobuf Schema + Code-Gen | `packages/connector-client/src/connector_client/proto/edm_message.proto` (K3 3D Objekt 2/3), `proto/edm_message_pb2.py` (generiert), `hatch_build.py` (Build-Hook) |
| EE-08-F2 v1 adapter_report.py löschen | (delete-only — ehemals `packages/core/src/core/models/adapter_report.py`) |
| EE-08-F3 ReportAssembler Refactor | `packages/connector-client/src/connector_client/assembly.py` (per-app, K3 3B §3.1 Header, sequence_number + first_report) |
| EE-08-F4 IoTCoreTransport (MQTT mTLS) | `packages/connector-client/src/connector_client/transport.py` (`IoTCoreTransport.start/stop/publish`, reconnect-loop, MQTT `client_id` = `connector_id` for AWS IoT policy match) |
| EE-08-F5 ConnectorClient + submit() | `packages/connector-client/src/connector_client/client.py` (lazy per-app Assembler, reset_session_id, K3 3B §5 user-properties builder) |
| EE-08-F6 bitshake_console Connector-Submit | `miniapps/bitshake-console/src/bitshake_console/app.py` (`connector` Field + `on_event()` submit) |
| EE-08-F7 K3 Wire-Format Validator | `tools/iot_listener.py` (MQTT-Subscribe + Decode + Validate + Sequence-Tracking) |
| EE-08-F8 connector.yaml Schema + Loader | `packages/connector-client/src/connector_client/config.py` (`ConnectorConfig`, `load_connector_config`, `${VAR}`-Substitution), `config/connector.yaml.example` |
| EE-08-F9 main.py Wiring + Smoke Test | `miniapps/apps_edge/src/apps_edge/main.py` (Connector-Lifecycle, Windows utf-8 stdout/stderr reconfig), `tests/integration/test_ee08_smoke.py` (live_aws Marker), `conftest.py` (auto-loads `.env`) |
| EE-10-F1 SUN2000 Modbus Simulator | `packages/adapter/tests/fixtures/sun2000_simulator.py` (Fixture + `solar_curve()`), `tools/sim/sun2000_sim.py` (CLI wrapper, Default-Port 5020) |
| EE-10-F2 SUN2000 Adapter + FLANK | `packages/adapter/adapters/sun2000.yaml` (signals[] + mapping[] interleaved MPPT), `packages/adapter/src/adapter/ingest/transport/modbus_tcp.py` (`register_base` Offset), `packages/adapter/src/adapter/behavior/engine.py` (FLANK-Implementierung mit Initial-State `None → A` = no-event) |
| EE-10-F3 PV DomainEvents | `packages/core/src/core/models/{domain.py,pv_events.py,pv_faults.py}` (`DomainEvent` Base, `DeviceStatusChanged`, `FaultDetected`, `FAULT_CODES` Lookup), `packages/core/src/core/signals/enums.py` (`DeviceStatus` Enum), `packages/adapter/src/adapter/normalize/pv_mapper.py` (`PvDomainEventMapper`) |
| EE-10-F4 pv_monitoring MiniApp | `packages/miniapp_frame/src/miniapp/application.py` (Multi-Application-Pattern), `miniapps/pv-monitoring/src/pv_monitoring/app.py` (`PvMonitoringApp` mit `pv_measurement` 15-Min-Buffer + `pv_domain_events` ≤ 1s inline) |
