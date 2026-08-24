"""Reject server code, secrets, and source maps in public release archives."""

from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Iterable

FORBIDDEN_PATH_PARTS = {
    "console",
    "contextdb_cloud",
    "server",
}
FORBIDDEN_FILENAMES = {
    ".env",
    "credentials.json",
    "formation.py",
    "formation_jobs.py",
    "gateway.py",
    "job_store.py",
    "tenancy.py",
}
FORBIDDEN_TEXT = (
    b"contextdb_cloud.gateway",
    b"contextdb_cloud.formation",
    b"contextdb_cloud.formation_jobs",
    b"FormationExistingMemory",
    b"existing_memories",
    b"existing_memory_context",
    b"EvolutionPlanner",
    b"commit_ledger",
    b"FormationJobStore",
    b"FormationWorker",
    b"recover_expired_leases",
    b"formation_recovery",
    b"cloud_formation_commits",
    b"TenantResolver",
    b"TenantContext",
    b"tenant_context",
    b"sourceMappingURL=",
)
SECRET_PATTERNS = (
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(rb"\b(?:cdb|cbe)_[A-Za-z0-9_-]{20,}\b"),
    re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
)
TEXT_SUFFIXES = {
    ".js",
    ".json",
    ".md",
    ".mjs",
    ".py",
    ".toml",
    ".ts",
    ".txt",
    ".yaml",
    ".yml",
}


def _validate_member(
    name: str,
    data: bytes,
    *,
    regular_file: bool = True,
) -> list[str]:
    errors: list[str] = []
    if not regular_file:
        errors.append(f"{name}: links and special archive members are forbidden")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        errors.append(f"{name}: unsafe archive path")
        return errors
    lowered_parts = {part.lower() for part in path.parts}
    forbidden_parts = lowered_parts.intersection(FORBIDDEN_PATH_PARTS)
    if forbidden_parts:
        errors.append(
            f"{name}: forbidden server path part {sorted(forbidden_parts)[0]}"
        )
    if path.name.lower() in FORBIDDEN_FILENAMES:
        errors.append(f"{name}: forbidden server or credential filename")
    if path.suffix.lower() == ".map":
        errors.append(f"{name}: source maps are not publishable")
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return errors
    for token in FORBIDDEN_TEXT:
        if token in data:
            errors.append(f"{name}: contains forbidden server symbol")
    for pattern in SECRET_PATTERNS:
        if pattern.search(data):
            errors.append(f"{name}: contains a possible secret")
    return errors


def _zip_members(path: Path) -> Iterable[tuple[str, bytes, bool]]:
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            yield member.filename, archive.read(member), True


def _tar_members(path: Path) -> Iterable[tuple[str, bytes, bool]]:
    with tarfile.open(path, "r:*") as archive:
        for member in archive.getmembers():
            if member.isdir():
                continue
            if not member.isfile():
                yield member.name, b"", False
                continue
            extracted = archive.extractfile(member)
            if extracted is None:
                yield member.name, b"", False
                continue
            yield member.name, extracted.read(), True


def inspect(path: Path) -> list[str]:
    if not path.is_file():
        return [f"{path}: artifact does not exist"]
    if path.suffix == ".whl":
        members = _zip_members(path)
    elif path.name.endswith((".tar.gz", ".tgz")):
        members = _tar_members(path)
    else:
        return [f"{path}: unsupported artifact type"]

    errors: list[str] = []
    count = 0
    for name, data, regular_file in members:
        count += 1
        errors.extend(
            _validate_member(name, data, regular_file=regular_file)
        )
    if count == 0:
        errors.append(f"{path}: artifact is empty")
    return errors


def main(arguments: list[str]) -> int:
    if not arguments:
        print("usage: inspect_release_artifacts.py ARCHIVE [ARCHIVE ...]")
        return 2
    errors: list[str] = []
    for argument in arguments:
        errors.extend(inspect(Path(argument)))
    if errors:
        for error in errors:
            print(f"artifact: {error}")
        return 1
    print(f"release artifact inspection passed ({len(arguments)} archive(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
