# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Exercise the reader against the closed export and deliberate mutations."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from .. import reconcile


class ReconcileTest(unittest.TestCase):
    packaged_root = Path(__file__).absolute().parent.parent

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root.chmod(0o755)
        (self.root / "tests").mkdir(mode=0o755)
        self.pin = hashlib.sha256(
            (self.packaged_root / reconcile.MANIFEST).read_bytes()
        ).hexdigest()
        self.baseline = reconcile.snapshot(self.packaged_root, self.pin)
        for name, body in self.baseline.items():
            self.put(name, body)
        self.put(reconcile.MANIFEST, (self.packaged_root / reconcile.MANIFEST).read_bytes())

    def put(self, name: str, data: bytes) -> None:
        path = self.root / name
        path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o644)

    def repin(self) -> str:
        data = reconcile.encode(
            {name: reconcile.fingerprint((self.root / name).read_bytes()) for name in reconcile.FILES}
        )
        self.put(reconcile.MANIFEST, data)
        return hashlib.sha256(data).hexdigest()

    def test_repeats_and_preserves_denominators(self) -> None:
        first = reconcile.reconcile(self.baseline)
        self.assertEqual(first, reconcile.reconcile(reconcile.snapshot(self.root, self.pin)))
        counts = json.loads(first)
        self.assertEqual(len(counts), 7)
        self.assertEqual(counts["first_round"], {"flagged": 186, "units": 336})
        self.assertEqual(counts["widening"], {"flagged": 69, "units": 151})
        self.assertEqual(counts["pooled"], {"flagged": 255, "units": 487})
        self.assertEqual(reconcile.snapshot(self.root, self.pin), self.baseline)

    def test_missing_extra_or_bytecode(self) -> None:
        source = self.root / "audit_strata.json"
        source.unlink()
        with self.assertRaisesRegex(reconcile.ReaderError, "unexpected directory inventory"):
            reconcile.snapshot(self.root, self.pin)
        self.put("audit_strata.json", self.baseline["audit_strata.json"])
        (self.root / "__pycache__").mkdir()
        with self.assertRaisesRegex(reconcile.ReaderError, "unexpected directory inventory"):
            reconcile.snapshot(self.root, self.pin)
        (self.root / "__pycache__").rmdir()
        self.put("tests/extra.pyc", b"cache")
        with self.assertRaisesRegex(reconcile.ReaderError, "unexpected directory inventory: tests"):
            reconcile.snapshot(self.root, self.pin)

    def test_tampered_data_and_wrong_external_pin(self) -> None:
        with self.assertRaisesRegex(reconcile.ReaderError, "manifest pin mismatch"):
            reconcile.snapshot(self.root, "0" * 64)
        self.put("audit_strata.json", b"{}\n")
        with self.assertRaisesRegex(reconcile.ReaderError, "member fingerprint mismatch: audit"):
            reconcile.snapshot(self.root, self.pin)

    def test_workflow_directory_is_closed(self) -> None:
        workflows = self.root / ".github/workflows"
        extra = workflows / "unlisted.yml"
        extra.touch()
        with self.assertRaisesRegex(reconcile.ReaderError, "unexpected directory inventory: workflows"):
            reconcile.snapshot(self.root, self.pin)
        extra.unlink()
        (workflows / "reader.yml").unlink()
        workflows.rmdir()
        workflows.symlink_to(self.packaged_root / ".github/workflows", target_is_directory=True)
        with self.assertRaisesRegex(reconcile.ReaderError, "not a directory: workflows"):
            reconcile.snapshot(self.root, self.pin)

    def test_nonregular_or_wrong_mode(self) -> None:
        source = self.root / "audit_strata.json"
        source.chmod(0o600)
        with self.assertRaisesRegex(reconcile.ReaderError, "wrong file mode"):
            reconcile.snapshot(self.root, self.pin)
        source.unlink()
        source.symlink_to(self.root / "frozen_counts.json")
        with self.assertRaisesRegex(reconcile.ReaderError, "not a single-link regular file"):
            reconcile.snapshot(self.root, self.pin)
        source.unlink()
        os.link(self.root / "frozen_counts.json", source)
        with self.assertRaisesRegex(reconcile.ReaderError, "not a single-link regular file"):
            reconcile.snapshot(self.root, self.pin)
        source.unlink()
        os.mkfifo(source)
        with self.assertRaisesRegex(reconcile.ReaderError, "not a single-link regular file"):
            reconcile.snapshot(self.root, self.pin)

    def test_malformed_or_unclosed_manifest(self) -> None:
        for data, message in (
            (b"{}\n", "manifest membership mismatch"),
            (b'{"a": 1, "a": 2}\n', "duplicate JSON key"),
            (reconcile.encode({"../README.md": {}}), "manifest membership mismatch"),
        ):
            with self.subTest(data=data):
                self.put(reconcile.MANIFEST, data)
                with self.assertRaisesRegex(reconcile.ReaderError, message):
                    reconcile.snapshot(self.root, hashlib.sha256(data).hexdigest())

    def test_count_schema_and_denominator(self) -> None:
        aggregate = json.loads(self.baseline["audit_strata.json"])
        for flagged, units in ((-1, 10), (11, 10), (0, 0), (True, 10), (1, 10.0)):
            with self.subTest(flagged=flagged, units=units):
                aggregate["first_round_verified"] = {"flagged": flagged, "units": units}
                with self.assertRaisesRegex(reconcile.ReaderError, "invalid count or denominator"):
                    reconcile.produce(reconcile.encode(aggregate))
        del aggregate["first_round_verified"]
        with self.assertRaisesRegex(reconcile.ReaderError, "count row identities mismatch"):
            reconcile.produce(reconcile.encode(aggregate))
        with self.assertRaisesRegex(reconcile.ReaderError, "duplicate JSON key"):
            reconcile.produce(b'{"a": {}, "a": {}}')

    def test_repin_of_valid_but_changed_input_fails_comparison(self) -> None:
        data = json.loads(self.baseline["audit_strata.json"])
        data["first_round_verified"]["flagged"] += 1
        data["first_round_not_verified"]["flagged"] -= 1
        self.put("audit_strata.json", reconcile.encode(data))
        changed = reconcile.snapshot(self.root, self.repin())
        self.assertEqual(reconcile.produce(changed["audit_strata.json"])["pooled"], (255, 487))
        with self.assertRaisesRegex(reconcile.ReaderError, "frozen comparison mismatch: pooled_verified"):
            reconcile.reconcile(changed)

    def test_producer_does_not_consume_comparator(self) -> None:
        actual = reconcile.produce(self.baseline["audit_strata.json"])
        data = json.loads(self.baseline["frozen_counts.json"])
        data["pooled"]["units"] += 1
        changed = {**self.baseline, "frozen_counts.json": reconcile.encode(data)}
        self.assertEqual(reconcile.produce(changed["audit_strata.json"]), actual)
        with self.assertRaisesRegex(reconcile.ReaderError, "frozen comparison mismatch: pooled$"):
            reconcile.reconcile(changed)
