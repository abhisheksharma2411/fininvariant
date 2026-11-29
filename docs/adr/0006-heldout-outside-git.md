# ADR 0006: Held-out tasks, salts and reference patches live outside git

Status: accepted (2026-11-29)

See docs/heldout_policy.md. Test-split bundles are committed to by sha256 in
`benchmark/test_metadata/commitments.json`; the bundles themselves, the
evaluation salt and every reference patch stay under `/private/`, which is
git-ignored and checked by `scripts/check_release.py`.
