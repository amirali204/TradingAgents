"""Build the metadata-only cTrader Open API compatibility wheel."""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

UPSTREAM_DISTRIBUTION = "ctrader_open_api"
UPSTREAM_VERSION = "0.9.2"
COMPAT_VERSION = "0.9.2.post1"
UPSTREAM_SHA256 = "dd163d9c590b264196146cc3fb2e3daf42d7331148ab9b15e03dfa0685f0fc53"
COMPAT_WHEEL_SHA256 = "cf9b3e9f948153d6c23a93d86dfc94534315737a365b3e44d28a48a14cb12b0f"
UPSTREAM_DIST_INFO = f"{UPSTREAM_DISTRIBUTION}-{UPSTREAM_VERSION}.dist-info"
COMPAT_DIST_INFO = f"{UPSTREAM_DISTRIBUTION}-{COMPAT_VERSION}.dist-info"
COMPAT_WHEEL_NAME = f"{UPSTREAM_DISTRIBUTION}-{COMPAT_VERSION}-py3-none-any.whl"
FIXED_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)

UPSTREAM_VERSION_LINE = b"Version: 0.9.2"
COMPAT_VERSION_LINE = b"Version: 0.9.2.post1"
UPSTREAM_REQUESTS_LINE = b"Requires-Dist: requests (==2.32.3)"
COMPAT_REQUESTS_LINE = b"Requires-Dist: requests (>=2.32.4,<3)"


class CompatibilityBuildError(RuntimeError):
    """The upstream artifact or compatibility output violated policy."""


@dataclass(frozen=True)
class UpstreamWheel:
    path: Path
    entries: dict[str, bytes]
    metadata_name: str
    record_name: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _record_hash(data: bytes) -> str:
    encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
    return f"sha256={encoded.decode('ascii')}"


def _validate_record(entries: dict[str, bytes], record_name: str) -> None:
    rows = csv.reader(io.StringIO(entries[record_name].decode("utf-8")))
    for name, encoded_hash, size in rows:
        if not encoded_hash:
            if name != record_name:
                raise CompatibilityBuildError(f"unexpected unhashed wheel entry: {name}")
            continue
        algorithm, expected = encoded_hash.split("=", 1)
        if algorithm != "sha256":
            raise CompatibilityBuildError(f"unsupported RECORD hash for {name}")
        try:
            data = entries[name]
        except KeyError as exc:
            raise CompatibilityBuildError(f"RECORD references missing entry: {name}") from exc
        actual = _record_hash(data).split("=", 1)[1]
        if actual != expected or len(data) != int(size):
            raise CompatibilityBuildError(f"RECORD verification failed for {name}")


def inspect_upstream(path: Path) -> UpstreamWheel:
    path = path.resolve()
    if not path.is_file():
        raise CompatibilityBuildError(f"upstream wheel does not exist: {path}")
    actual_hash = sha256_file(path)
    if actual_hash != UPSTREAM_SHA256:
        raise CompatibilityBuildError(
            f"upstream SHA-256 mismatch: expected {UPSTREAM_SHA256}, got {actual_hash}"
        )
    if not zipfile.is_zipfile(path):
        raise CompatibilityBuildError("upstream artifact is not a wheel/ZIP archive")

    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise CompatibilityBuildError("upstream wheel contains a corrupt entry")
        entries = {name: archive.read(name) for name in archive.namelist()}

    metadata_name = f"{UPSTREAM_DIST_INFO}/METADATA"
    record_name = f"{UPSTREAM_DIST_INFO}/RECORD"
    if metadata_name not in entries or record_name not in entries:
        raise CompatibilityBuildError("upstream wheel has unexpected distribution metadata")
    _validate_record(entries, record_name)

    metadata = entries[metadata_name]
    required_lines = (
        b"Name: ctrader_open_api",
        UPSTREAM_VERSION_LINE,
        UPSTREAM_REQUESTS_LINE,
        b"Requires-Dist: Twisted (==24.3.0)",
        b"Requires-Dist: protobuf (==3.20.1)",
        b"Requires-Dist: pyOpenSSL (==24.1.0)",
    )
    for line in required_lines:
        if metadata.count(line) != 1:
            raise CompatibilityBuildError(
                f"upstream METADATA does not contain exactly one expected line: {line!r}"
            )
    return UpstreamWheel(path, entries, metadata_name, record_name)


def _patched_metadata(metadata: bytes) -> bytes:
    if metadata.count(UPSTREAM_VERSION_LINE) != 1:
        raise CompatibilityBuildError("upstream version metadata is not uniquely patchable")
    if metadata.count(UPSTREAM_REQUESTS_LINE) != 1:
        raise CompatibilityBuildError("upstream requests metadata is not uniquely patchable")
    patched = metadata.replace(UPSTREAM_VERSION_LINE, COMPAT_VERSION_LINE)
    patched = patched.replace(UPSTREAM_REQUESTS_LINE, COMPAT_REQUESTS_LINE)
    patched_lines = patched.splitlines()
    if UPSTREAM_REQUESTS_LINE in patched_lines or UPSTREAM_VERSION_LINE in patched_lines:
        raise CompatibilityBuildError("authorized metadata replacement was incomplete")
    return patched


def _build_record(entries: dict[str, bytes], record_name: str) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    for name in sorted(entries):
        data = entries[name]
        writer.writerow((name, _record_hash(data), len(data)))
    writer.writerow((record_name, "", ""))
    return stream.getvalue().encode("utf-8")


def compatibility_entries(upstream: UpstreamWheel) -> dict[str, bytes]:
    output: dict[str, bytes] = {}
    for name, data in upstream.entries.items():
        if name == upstream.record_name:
            continue
        target_name = name
        if name.startswith(f"{UPSTREAM_DIST_INFO}/"):
            target_name = f"{COMPAT_DIST_INFO}/{name.removeprefix(f'{UPSTREAM_DIST_INFO}/')}"
        if name == upstream.metadata_name:
            data = _patched_metadata(data)
        output[target_name] = data

    record_name = f"{COMPAT_DIST_INFO}/RECORD"
    output[record_name] = _build_record(output, record_name)
    _verify_source_equivalence(upstream.entries, output)
    return output


def _verify_source_equivalence(
    upstream_entries: dict[str, bytes], compatibility: dict[str, bytes]
) -> None:
    source_names = sorted(name for name in upstream_entries if name.startswith("ctrader_open_api/"))
    if not source_names:
        raise CompatibilityBuildError("upstream wheel contains no SDK package source")
    for name in source_names:
        if compatibility.get(name) != upstream_entries[name]:
            raise CompatibilityBuildError(f"SDK source changed unexpectedly: {name}")

    for suffix in ("AUTHORS.md", "LICENSE", "WHEEL"):
        before = upstream_entries[f"{UPSTREAM_DIST_INFO}/{suffix}"]
        after = compatibility[f"{COMPAT_DIST_INFO}/{suffix}"]
        if before != after:
            raise CompatibilityBuildError(f"packaging file changed unexpectedly: {suffix}")
    if compatibility.get("LICENSE") != upstream_entries.get("LICENSE"):
        raise CompatibilityBuildError("top-level license changed unexpectedly")


def _write_wheel(entries: dict[str, bytes], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with zipfile.ZipFile(
            temporary_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
            strict_timestamps=True,
        ) as archive:
            for name in sorted(entries):
                info = zipfile.ZipInfo(name, FIXED_ZIP_TIMESTAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, entries[name], compresslevel=9)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def build_compatibility_wheel(upstream_path: Path, output_dir: Path) -> Path:
    upstream = inspect_upstream(upstream_path)
    entries = compatibility_entries(upstream)
    destination = output_dir.resolve() / COMPAT_WHEEL_NAME
    _write_wheel(entries, destination)

    with zipfile.ZipFile(destination) as archive:
        written = {name: archive.read(name) for name in archive.namelist()}
    expected_record = f"{COMPAT_DIST_INFO}/RECORD"
    _validate_record(written, expected_record)
    _verify_source_equivalence(upstream.entries, written)
    actual_hash = sha256_file(destination)
    if actual_hash != COMPAT_WHEEL_SHA256:
        raise CompatibilityBuildError(
            "compatibility wheel is not reproducible: "
            f"expected {COMPAT_WHEEL_SHA256}, got {actual_hash}"
        )
    return destination


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-wheel", required=True, type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("dist/ctrader-compat"))
    return parser


def main() -> int:
    if sys.version_info[:2] != (3, 12):
        raise CompatibilityBuildError("build must run with Python 3.12")
    arguments = _parser().parse_args()
    wheel = build_compatibility_wheel(arguments.upstream_wheel, arguments.output_dir)
    print(f"upstream_sha256={UPSTREAM_SHA256}")
    print(f"compatibility_wheel={wheel}")
    print(f"compatibility_wheel_sha256={sha256_file(wheel)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
