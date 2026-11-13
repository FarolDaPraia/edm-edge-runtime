"""ConnectorConfig — Pydantic v2 Schema + YAML Loader (EE-08-F8-US1).

Lädt `/etc/edm/connector.yaml` (oder beliebigen Pfad), substituiert
${ENV_VAR}-Platzhalter aus os.environ und validiert via Pydantic.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

_ENV_PATTERN = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


def _substitute_in_string(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        try:
            return os.environ[name]
        except KeyError as exc:
            raise ValueError(f"Environment variable not set: ${{{name}}}") from exc

    return _ENV_PATTERN.sub(repl, value)


def _substitute_env(node):
    """Recursively walk a parsed-YAML structure and substitute ${VAR} in string values.

    Operating on the parsed structure (rather than raw text) avoids matching
    placeholders that appear inside YAML comments — those are stripped by
    yaml.safe_load before we see the data.
    """
    if isinstance(node, dict):
        return {k: _substitute_env(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_substitute_env(v) for v in node]
    if isinstance(node, str):
        return _substitute_in_string(node)
    return node


class TlsSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ca: Path
    cert: Path
    key: Path


class CloudSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: str
    port: int = 8883
    topic_template: str = "edm/{connector_id}/reports"
    tls: TlsSection

    @field_validator("endpoint")
    @classmethod
    def endpoint_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("cloud.endpoint darf nicht leer sein")
        return v


class EdmSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connector_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)

    @field_validator("connector_id")
    @classmethod
    def connector_id_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("edm.connector_id darf nicht leer sein")
        return v


class ConnectorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edm: EdmSection
    cloud: CloudSection

    def render_topic(self) -> str:
        return self.cloud.topic_template.format(connector_id=self.edm.connector_id)


def load_connector_config(path: Path) -> ConnectorConfig:
    """Load YAML, substitute ${VAR} in string values, validate via Pydantic."""
    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise ValueError(f"connector config must be a YAML mapping: {path}")
    data = _substitute_env(data)
    try:
        return ConnectorConfig.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"connector.yaml validation failed for {path}:\n{exc}") from exc
