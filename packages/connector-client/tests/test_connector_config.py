"""EE-08-F8-US1 — connector.yaml schema + loader + ENV-substitution."""

from __future__ import annotations

from pathlib import Path

import pytest
from connector_client.config import ConnectorConfig, load_connector_config


def _write_yaml(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def test_loader_with_all_fields_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_IOT_ENDPOINT", "iot.eu-central-1.amazonaws.com")
    monkeypatch.setenv("AWS_IOT_CA_PATH", "/etc/edm/certs/ca.pem")
    monkeypatch.setenv("AWS_IOT_CERT_PATH", "/etc/edm/certs/cert.pem")
    monkeypatch.setenv("AWS_IOT_KEY_PATH", "/etc/edm/certs/key.pem")

    yaml_text = """
edm:
  connector_id: edm_demo_01
  tenant_id: demo

cloud:
  endpoint: ${AWS_IOT_ENDPOINT}
  port: 8883
  topic_template: "edm/{connector_id}/reports"
  tls:
    ca: ${AWS_IOT_CA_PATH}
    cert: ${AWS_IOT_CERT_PATH}
    key: ${AWS_IOT_KEY_PATH}
""".strip()

    cfg_path = _write_yaml(tmp_path / "connector.yaml", yaml_text)
    cfg = load_connector_config(cfg_path)

    assert isinstance(cfg, ConnectorConfig)
    assert cfg.edm.connector_id == "edm_demo_01"
    assert cfg.edm.tenant_id == "demo"
    assert cfg.cloud.endpoint == "iot.eu-central-1.amazonaws.com"
    assert cfg.cloud.port == 8883
    assert cfg.cloud.tls.ca == Path("/etc/edm/certs/ca.pem")
    assert cfg.cloud.tls.cert == Path("/etc/edm/certs/cert.pem")
    assert cfg.cloud.tls.key == Path("/etc/edm/certs/key.pem")


def test_loader_uses_default_port_and_topic_template(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_IOT_ENDPOINT", "iot.example.com")
    yaml_text = """
edm:
  connector_id: c1
  tenant_id: t1

cloud:
  endpoint: ${AWS_IOT_ENDPOINT}
  tls:
    ca: /tmp/ca.pem
    cert: /tmp/cert.pem
    key: /tmp/key.pem
""".strip()
    cfg_path = _write_yaml(tmp_path / "connector.yaml", yaml_text)
    cfg = load_connector_config(cfg_path)

    assert cfg.cloud.port == 8883
    assert cfg.cloud.topic_template == "edm/{connector_id}/reports"


def test_topic_render_substitutes_connector_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_IOT_ENDPOINT", "iot.example.com")
    yaml_text = """
edm:
  connector_id: edm_demo_01
  tenant_id: demo

cloud:
  endpoint: ${AWS_IOT_ENDPOINT}
  tls:
    ca: /tmp/ca.pem
    cert: /tmp/cert.pem
    key: /tmp/key.pem
""".strip()
    cfg_path = _write_yaml(tmp_path / "connector.yaml", yaml_text)
    cfg = load_connector_config(cfg_path)

    assert cfg.render_topic() == "edm/edm_demo_01/reports"


def test_loader_raises_on_missing_env_var(tmp_path: Path) -> None:
    yaml_text = """
edm:
  connector_id: c
  tenant_id: t

cloud:
  endpoint: ${UNSET_ENV_VAR_F8_TEST}
  tls:
    ca: /tmp/ca.pem
    cert: /tmp/cert.pem
    key: /tmp/key.pem
""".strip()
    cfg_path = _write_yaml(tmp_path / "connector.yaml", yaml_text)

    with pytest.raises(ValueError, match="UNSET_ENV_VAR_F8_TEST"):
        load_connector_config(cfg_path)


def test_loader_raises_on_empty_connector_id(tmp_path: Path) -> None:
    yaml_text = """
edm:
  connector_id: ""
  tenant_id: t

cloud:
  endpoint: x
  tls:
    ca: /tmp/ca.pem
    cert: /tmp/cert.pem
    key: /tmp/key.pem
""".strip()
    cfg_path = _write_yaml(tmp_path / "connector.yaml", yaml_text)

    with pytest.raises(ValueError, match="connector_id"):
        load_connector_config(cfg_path)
