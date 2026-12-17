# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Reconcile recorded comparison counts without re-running the audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path
from typing import NamedTuple

MANIFEST = "TREE.json"
WORKFLOW: str = ".github/workflows/reader.yml"
FILES = (
    WORKFLOW,
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "audit_strata.json",
    "frozen_counts.json",
    "reconcile.py",
    "tests/test_reconcile.py",
)
STRATA = (
    "first_round_verified",
    "first_round_not_verified",
    "widening_verified",
    "widening_not_verified",
)
TOTALS = (
    "first_round",
    "widening",
    "widening_verified",
    "widening_not_verified",
    "pooled_verified",
    "pooled_not_verified",
    "pooled",
)


class ReaderError(ValueError):
    """An invalid export or a mismatch with the frozen comparison."""


class Count(NamedTuple):
    flagged: int
    units: int


def encode(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReaderError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def decode(data: bytes) -> object:
    value = json.loads(data, object_pairs_hook=unique_object)
    if data != encode(value):
        raise ReaderError("noncanonical JSON")
    return value


def regular_bytes(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ReaderError(f"not a single-link regular file: {path.name}")
    if stat.S_IMODE(info.st_mode) != 0o644:
        raise ReaderError(f"wrong file mode: {path.name}")
    return path.read_bytes()


def check_directory(path: Path, names: set[str]) -> None:
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ReaderError(f"not a directory: {path.name}")
    if stat.S_IMODE(path.lstat().st_mode) != 0o755:
        raise ReaderError(f"wrong directory mode: {path.name}")
    if {child.name for child in path.iterdir()} != names:
        raise ReaderError(f"unexpected directory inventory: {path.name}")


def fingerprint(data: bytes) -> dict[str, str | int]:
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def snapshot(root: Path, pin: str) -> dict[str, bytes]:
    """Read only the finite layout; never resolve paths from the manifest."""
    check_directory(root, {name for name in FILES if "/" not in name} | {MANIFEST, "tests", ".github"})
    check_directory(root / "tests", {"test_reconcile.py"})
    check_directory(root / ".github", {"workflows"})
    check_directory(root / ".github/workflows", {"reader.yml"})
    manifest = regular_bytes(root / MANIFEST)
    if not re.fullmatch(r"[0-9a-f]{64}", pin) or hashlib.sha256(manifest).hexdigest() != pin:
        raise ReaderError("manifest pin mismatch")
    members = decode(manifest)
    if not isinstance(members, dict) or set(members) != set(FILES):
        raise ReaderError("manifest membership mismatch")
    data = {name: regular_bytes(root / name) for name in FILES}
    for name, body in data.items():
        if encode(members[name]) != encode(fingerprint(body)):
            raise ReaderError(f"member fingerprint mismatch: {name}")
    return data


def parse_counts(data: bytes, keys: tuple[str, ...]) -> dict[str, Count]:
    document = decode(data)
    if not isinstance(document, dict) or set(document) != set(keys):
        raise ReaderError("count row identities mismatch")
    parsed = {}
    for name in keys:
        row = document[name]
        if not isinstance(row, dict) or set(row) != {"flagged", "units"}:
            raise ReaderError(f"wrong count fields: {name}")
        flagged, units = row["flagged"], row["units"]
        if type(flagged) is not int or type(units) is not int or not 0 <= flagged <= units or units <= 0:
            raise ReaderError(f"invalid count or denominator: {name}")
        parsed[name] = Count(flagged, units)
    return parsed


def add(first: Count, second: Count) -> Count:
    return Count(first.flagged + second.flagged, first.units + second.units)


def produce(aggregate: bytes) -> dict[str, Count]:
    first_venue, first_other, wide_venue, wide_other = parse_counts(aggregate, STRATA).values()
    first = add(first_venue, first_other)
    widening = add(wide_venue, wide_other)
    return {
        "first_round": first,
        "widening": widening,
        "widening_verified": wide_venue,
        "widening_not_verified": wide_other,
        "pooled_verified": add(first_venue, wide_venue),
        "pooled_not_verified": add(first_other, wide_other),
        "pooled": add(first, widening),
    }


def reconcile(verified: dict[str, bytes]) -> bytes:
    actual = produce(verified["audit_strata.json"])
    expected = parse_counts(verified["frozen_counts.json"], TOTALS)
    for name in TOTALS:
        if actual[name] != expected[name]:
            raise ReaderError(f"frozen comparison mismatch: {name}")
    return encode({name: {"flagged": count.flagged, "units": count.units} for name, count in actual.items()})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pin", required=True, help="independently supplied TREE.json SHA-256")
    parser.add_argument("action", choices=("verify", "replay"))
    args = parser.parse_args()
    try:
        data = snapshot(Path(__file__).absolute().parent, args.pin)
        if args.action == "replay":
            sys.stdout.buffer.write(reconcile(data))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"BLOCKED: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
