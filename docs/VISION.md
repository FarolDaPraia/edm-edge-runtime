# EDM — Product Vision

This document gives the context for this repository: what the wider platform is meant to
be, which part of it is implemented here, and which problems it addresses. It describes
the concept, not a finished product.

## The idea

Energy assets (solar, wind, batteries, heat pumps, grid equipment) speak many protocols,
and even where the protocol is shared, the *meaning* of a signal is not. Every plant, every
manufacturer and every operator ends up with its own mapping tables and one-off
integrations.

**EDM (Energy Data Management)** is planned as a neutral, vendor-agnostic semantic layer:
one shared, machine-readable language for what a signal is called, which unit it has and
how it is interpreted. Define it once, use it everywhere.

EDM **observes**. It reads, normalizes and records. It does not control assets.

## The seven building blocks

| # | Block | Purpose | In this repo |
|---|---|---|---|
| 01 | Rulebook | Defines the shared language for devices and plants | no |
| 02 | Device profile | Describes what one device measures and reports | no |
| 03 | **Adapter** | Reads raw device data and translates it into EDM events | **yes** |
| 04 | **Connector client** | Coordinates adapters and hands data over securely (Protobuf over mTLS) | **yes** |
| 05 | Tenant hub | The operator's isolated data space in the cloud | no |
| 06 | Cloud hub | Rules and shared files for exchange between operators | no |
| 07 | Service platform | Dashboards and analysis for the operator | no |

## Why tenant hub and cloud hub matter

The adapter and the connector client make a single site readable. The vision of
interoperability sits one level above:

- **Tenant hub.** Every operator keeps its own data in its own tenant. The data stays with
  the operator.
- **Cloud hub.** Tenants exchange data through shared EDM files (domain files, shared
  files for units and phases), strictly versioned and shaped in an open proposal process.
- **Result.** A scenario defined in one tenant runs in every other tenant. Point to point,
  six parties need 15 translations; with a shared language each translates once: six.

These two blocks are not implemented here.

## Customer stories

### 1. The farmer with a solar roof
*Small plant operators.* A farmer has solar panels on the barn and a small wind turbine.
Today he receives one number at the end of the month and has to trust it: how much did the
plant produce, was it curtailed, is the invoice right? With EDM he sees daily what the plant
produced, when it was curtailed and why, with a tamper-proof log. **EDM gives the farmer
his own data back.**

### 2. The grid that finally understands itself
*Grid operators and their SCADA data.* A grid operator's SCADA system produces millions of
measurement points per day in a format only the SCADA system understands. Analyzing them
means hiring specialists each time. With EDM the data is translated once into an open,
uniform format and can be used for planning, forecasting and AI models, independent of the
SCADA vendor. **EDM gives the operator full control over its own grid data.**

### 3. The meter you can trust
*Smart-meter gateways.* Operators may briefly throttle devices such as heat pumps. Today the
household rarely learns what happened. With EDM every intervention is documented: when, how
long, why. On request the operator can show it: "Yesterday we throttled your heat pump for 12
minutes, here is the record." **EDM lays the foundation for trust; the operator builds the
customer relationship on top.**

### 4. The energy system that thinks without locking you in
*Smart energy management.* Home energy systems often tie the owner to one manufacturer's
ecosystem. An EDM-based box connects solar, battery, heat pump and car regardless of brand,
and learns new devices when they are added. **No lock-in, no hidden switching cost.**

### 5. The direct marketer who finally gets proof
*Direct marketing of wind and solar power.* When a grid operator curtails a plant, the
numbers of operator, marketer and grid operator rarely match, and settlement is negotiated for
months. With EDM the actual feed-in is read at the generator and correlated with the
curtailment: what was produced, when it was throttled, how much energy was lost. **EDM turns
a negotiation into evidence.**

## What this repository shows

Of everything above, this repository contains the edge side only: the adapter and the
connector client, with the event bus and mini-apps in between. The stories above are the
problems the full platform is meant to solve; the guarantees they mention (for example
tamper-proof logging) belong to the blocks that are not implemented here.

The code was built specification-first: epics, features and user stories with acceptance
criteria were written before implementation, AI agents implemented them, and every class
traces back to its story. See [`SPEC-TRACEABILITY.md`](SPEC-TRACEABILITY.md).
