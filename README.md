# edm-edge-runtime

[![CI](https://github.com/FarolDaPraia/edm-edge-runtime/actions/workflows/ci.yml/badge.svg)](https://github.com/FarolDaPraia/edm-edge-runtime/actions/workflows/ci.yml)

Edge runtime of **EDM (Energy Data Management)**: a vendor-agnostic platform that turns
heterogeneous energy-asset protocols (Modbus, MQTT, …) into one semantic event model and
ships it securely to the cloud.

> **About this repository.** This is a portfolio project. It shows how I took an idea,
> worked it into a concept, learned a new technical domain (decentralised energy systems)
> and implemented it — specification-first, with AI agents doing the implementation.
> It is not a product release and is not intended for production use.

*Kurzfassung (DE):* Edge-Laufzeit einer herstellerunabhängigen Energie-Datenplattform.
Das Projekt entstand spec-driven: Epics, Features und User Stories mit Akzeptanzkriterien
wurden zuerst geschrieben, KI-Agenten haben sie umgesetzt, jede Klasse ist auf ihre Story
zurückführbar (siehe [`docs/SPEC-TRACEABILITY.md`](docs/SPEC-TRACEABILITY.md)).

## What it does

```
Hardware (Modbus TCP / MQTT)
        │
   [ adapter ]   ingest → normalize → behavior (events)
        │
   [ event-bus ] ──► [ mini-apps ]  (one mini-app = one use case)
        │
   [ connector-client ]  Protobuf over mTLS ──► AWS IoT Core
```

Design principles: strict layer separation, observe-only in OT environments (EDM reads and
audits, it never controls), semantic mapping kept separate from protocol details.

## Layout

| Path | Purpose |
|---|---|
| `packages/core` | shared models (`MeasurementEvent`, domain events, units) |
| `packages/adapter` | ingest, normalize and behavior layers; Modbus TCP and MQTT transports |
| `packages/event-bus` | asyncio event bus and subscriber registry |
| `packages/miniapp_frame` | mini-app base, registry, multi-application pattern |
| `packages/connector-client` | Protobuf wire format, mTLS transport to AWS IoT Core |
| `miniapps/` | example use cases, e.g. `pv-monitoring` for a PV inverter |
| `hw_adapters/` | concrete adapter configuration (smart meter) |
| `tools/` | wire-format validator, inverter simulator |

## How it was built

1. Architecture decisions are discussed and recorded first.
2. Work is split into Epics → Features → User Stories with acceptance criteria.
3. AI agents implement a story; a human reviews against the acceptance criteria.
4. Code is checked against the spec again before the next story ("reality check").

Details and the story-to-module mapping: [`docs/SPEC-TRACEABILITY.md`](docs/SPEC-TRACEABILITY.md). Product context and customer stories: [`docs/VISION.md`](docs/VISION.md). Overview slides: [`docs/edm-edge-runtime-overview.pdf`](docs/edm-edge-runtime-overview.pdf).

## Development

```bash
uv sync --all-packages
uv run pytest -m "not live_aws"
uv run ruff check .
```

The `live_aws` tests need a real AWS IoT endpoint and hardware; copy `.env.example` to
`.env` and place your own certificates under `./certs/` (git-ignored).

The PV inverter adapter was modelled on the Huawei SUN2000 Modbus
interface definition; fault-code descriptions are short generic paraphrases.

## License

Apache License 2.0 — see [`LICENSE`](LICENSE).
