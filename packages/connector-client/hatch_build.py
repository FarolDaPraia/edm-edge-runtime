"""Hatch Build-Hook: protobuf-Code-Generierung beim Build (EE-08-F1-US2).

Generiert `src/connector_client/proto/edm_message_pb2.py` aus
`src/connector_client/proto/edm_message.proto` via `python -m grpc_tools.protoc`.

Generated Code wird ins Repo committed (siehe US-AC6) — der Hook regeneriert
ihn nur bei Build, damit Schema-Änderungen nicht vergessen werden.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class ProtoBuildHook(BuildHookInterface):
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict) -> None:
        proto_dir = Path(self.root) / "src" / "connector_client" / "proto"
        proto_file = proto_dir / "edm_message.proto"
        if not proto_file.exists():
            raise RuntimeError(f"Schema-Datei fehlt: {proto_file}")

        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "grpc_tools.protoc",
                    f"-I{proto_dir}",
                    f"--python_out={proto_dir}",
                    str(proto_file),
                ],
                check=True,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "grpc_tools nicht gefunden — install protobuf-compiler "
                "(pip install grpcio-tools) als Build-Dependency."
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                f"protoc-Generation fehlgeschlagen (Exit {exc.returncode}): siehe stderr"
            ) from exc
