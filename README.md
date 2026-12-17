# Private vector search: comparison-audit counts

This reader reconciles seven count pairs in the audit findings of *SoK: Do
Private Vector Search Rankings Survive a Matched Comparison?* It adds four
already recorded round-by-venue-status strata from `audit_strata.json`, then
checks the result against `frozen_counts.json`, a separate projection of the
paper's frozen claim bindings. The comparator is not an input to the arithmetic.

Run from the parent of a clean `reader` extraction with CPython 3.12 on Linux.
Only the standard library is needed. Set `PIN` to the lowercase SHA-256 of
`TREE.json` from the trusted delivery receipt, not a hash computed from an
untrusted extraction. Run in a no-network environment (`unshare -Urn` on Linux
systems that allow user and network namespaces, for example):

```sh
unshare -Urn python3.12 -I -B reader/reconcile.py --pin "$PIN" verify
unshare -Urn python3.12 -I -B reader/reconcile.py --pin "$PIN" replay
unshare -Urn python3.12 -E -s -B -m unittest -v reader.tests.test_reconcile
unshare -Urn python3.12 -I -B reader/reconcile.py --pin "$PIN" verify
```

`verify` exits silently on success. `replay` writes JSON to stdout only after
all seven counts match; it takes no output path and does not cache results.
A bad package or a difference in a count pair is `BLOCKED` (nonzero). Keep any
redirected output outside `reader`. The manifest binds nine files by SHA-256
and byte count; the reader also checks the exact paths, types and modes
(0644 files, 0755 directories). The manifest itself is pinned externally.
The pin does not authorize a replacement manifest or substitute for a trusted
copy of the code. The GitHub workflow takes its manifest pin from the same
commit as the archive. It checks that commit for self-consistency, not against
the trusted delivery receipt.

| Recorded population | Flagged / comparison units |
| --- | ---: |
| First round | 186 / 336 |
| Widening round | 69 / 151 |
| Widening, verified venue record | 54 / 124 |
| Widening, no verified venue record | 15 / 27 |
| Pooled, verified venue record | 65 / 160 |
| Pooled, no verified venue record | 190 / 327 |
| Both rounds pooled | 255 / 487 |

The pinned v22 record and its frozen claim bindings give 255 / 487 pooled.
An earlier handover synopsis says 250 / 476. These are not interchangeable;
this replay uses v22 and does not resolve the discrepancy.

The denominator is **coded comparison units** in the stated population, not
papers or independent trials. Some table rows overlap; do not sum the table.
The flag is the study's planned, model-coded mismatch on trust model, stated
leakage difference, or dataset/size. A flag does not establish an invalid
comparison, and the labels were not human-checked. The screen was incomplete;
round and topic confound the venue comparison. This arithmetic does not reproduce
paper weights, intervals, screening, coding, system measurements, ranking
judgments, or the full study. No original audit rows, survey, corpora, or system
implementations are needed or included.

This is an unpublished review snapshot, not a public release or an
anonymous reviewer download. Distribution remains a separate decision.

## License

The reader code uses the MIT license in [LICENSE](LICENSE). This does not
change the scope of the reader or license the original study materials.
