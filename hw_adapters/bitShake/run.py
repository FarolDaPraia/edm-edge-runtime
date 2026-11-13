# hw_adapters/bitShake/run.py

"""bitShake Hardware Adapter — Entrypoint.

Migriert aus `adapters/smartmeterreader-mt631/run.py`.
Wiring auf neue 3-Schichten-Architektur + Signal Bus ausstehend.
"""

from __future__ import annotations

import os


def main() -> None:
    base = os.path.dirname(__file__)
    config_path = os.path.join(base, "config.yaml")
    raise NotImplementedError(f"Adapter-Wiring ausstehend (config: {config_path})")


if __name__ == "__main__":
    main()
