from __future__ import annotations

import importlib
import os
import zipfile
from email.parser import BytesParser
from pathlib import Path

import pytest

from tools.build_ctrader_open_api_compat import (
    COMPAT_DIST_INFO,
    COMPAT_REQUESTS_LINE,
    COMPAT_VERSION,
    COMPAT_WHEEL_SHA256,
    UPSTREAM_DIST_INFO,
    UPSTREAM_REQUESTS_LINE,
    UPSTREAM_SHA256,
    UPSTREAM_VERSION,
    inspect_upstream,
    sha256_file,
)


def _upstream_path() -> Path:
    configured = os.environ.get("CTRADER_UPSTREAM_WHEEL")
    if not configured:
        pytest.skip("CTRADER_UPSTREAM_WHEEL is required for upstream artifact tests")
    return Path(configured)


@pytest.fixture(scope="module")
def upstream():
    return inspect_upstream(_upstream_path())


@pytest.fixture(scope="module")
def compatibility_wheel():
    configured = os.environ.get("CTRADER_COMPAT_WHEEL")
    if not configured:
        pytest.skip("CTRADER_COMPAT_WHEEL is required for compatibility artifact tests")
    wheel = Path(configured)
    assert sha256_file(wheel) == COMPAT_WHEEL_SHA256
    return wheel


def _entries(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _metadata(entries: dict[str, bytes], dist_info: str):
    return BytesParser().parsebytes(entries[f"{dist_info}/METADATA"])


def test_upstream_package_sha_and_identity(upstream):
    assert sha256_file(upstream.path) == UPSTREAM_SHA256
    metadata = _metadata(upstream.entries, UPSTREAM_DIST_INFO)
    assert metadata["Name"] == "ctrader_open_api"
    assert metadata["Version"] == UPSTREAM_VERSION


def test_compatibility_version_and_requests_metadata(compatibility_wheel):
    entries = _entries(compatibility_wheel)
    metadata = _metadata(entries, COMPAT_DIST_INFO)
    requirements = metadata.get_all("Requires-Dist")
    assert metadata["Version"] == COMPAT_VERSION
    assert COMPAT_VERSION != UPSTREAM_VERSION
    assert "requests (>=2.32.4,<3)" in requirements
    assert "requests (==2.32.3)" not in requirements
    assert UPSTREAM_REQUESTS_LINE not in entries[f"{COMPAT_DIST_INFO}/METADATA"]
    assert COMPAT_REQUESTS_LINE in entries[f"{COMPAT_DIST_INFO}/METADATA"]


def test_compatibility_retains_sdk_runtime_dependencies(compatibility_wheel):
    metadata = _metadata(_entries(compatibility_wheel), COMPAT_DIST_INFO)
    requirements = set(metadata.get_all("Requires-Dist"))
    assert "Twisted (==24.3.0)" in requirements
    assert "protobuf (==3.20.1)" in requirements
    assert "pyOpenSSL (==24.1.0)" in requirements


def test_all_sdk_and_generated_protobuf_sources_are_unchanged(upstream, compatibility_wheel):
    compatibility = _entries(compatibility_wheel)
    python_sources = {
        name: data
        for name, data in upstream.entries.items()
        if name.startswith("ctrader_open_api/") and name.endswith(".py")
    }
    assert python_sources
    assert any(name.endswith("_pb2.py") for name in python_sources)
    for name, data in python_sources.items():
        assert compatibility[name] == data


def test_only_authorized_metadata_content_changes(upstream, compatibility_wheel):
    compatibility = _entries(compatibility_wheel)
    changed = set()
    for name, data in upstream.entries.items():
        if name == f"{UPSTREAM_DIST_INFO}/RECORD":
            continue
        target = name.replace(UPSTREAM_DIST_INFO, COMPAT_DIST_INFO, 1)
        if compatibility[target] != data:
            changed.add(target)
    assert changed == {f"{COMPAT_DIST_INFO}/METADATA"}

    upstream_lines = upstream.entries[f"{UPSTREAM_DIST_INFO}/METADATA"].splitlines()
    compatibility_lines = compatibility[f"{COMPAT_DIST_INFO}/METADATA"].splitlines()
    assert [line for line in upstream_lines if line not in compatibility_lines] == [
        b"Version: 0.9.2",
        b"Requires-Dist: requests (==2.32.3)",
    ]
    assert [line for line in compatibility_lines if line not in upstream_lines] == [
        b"Version: 0.9.2.post1",
        b"Requires-Dist: requests (>=2.32.4,<3)",
    ]


def test_compatibility_wheel_has_deterministic_archive_layout(compatibility_wheel):
    with zipfile.ZipFile(compatibility_wheel) as archive:
        assert archive.namelist() == sorted(archive.namelist())
        assert {entry.date_time for entry in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_protobuf_only_imports_do_not_call_requests_get(monkeypatch):
    requests = pytest.importorskip("requests")
    calls = []

    def forbidden_get(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("protobuf-only SDK imports must not call requests.get")

    monkeypatch.setattr(requests, "get", forbidden_get)
    package = pytest.importorskip("ctrader_open_api")
    importlib.import_module("ctrader_open_api.client")
    importlib.import_module("ctrader_open_api.tcpProtocol")
    protobuf_module = importlib.import_module("ctrader_open_api.protobuf")
    common_messages = importlib.import_module("ctrader_open_api.messages.OpenApiCommonMessages_pb2")
    assert package.Client
    assert package.TcpProtocol
    assert protobuf_module.Protobuf
    assert common_messages.ProtoHeartbeatEvent()
    assert calls == []
