# Release checklist

Two kinds of release, with different gates. Neither has happened.

## A. Repository push (done for v0.1.0.dev0)

- [x] `scripts/check_release.py` passes: no tracked path under `private/`, no
      `*.patch` under `benchmark/`, no committed held-out bundle, no e-mail
      address other than allowed project contacts, no secret-shaped strings,
      no assistant co-author trailers.
- [x] gitleaks over full history (CI `security` job); one documented false
      positive in `.gitleaksignore` (a Stripe documentation example key).
- [x] pip-audit over `requirements-dev.lock` (CI `security` job).
- [x] Licenses: Apache-2.0 (code, official text), CC BY 4.0 (data).
- [x] CITATION.cff, codemeta.json, .zenodo.json carry no DOI.

## B. Archival research release (Zenodo DOI): blocked

Blocked until the project owner explicitly approves it. Before it:

- [ ] Decide the held-out strategy (issue #6). Options:
  1. **Delayed release**: publish held-out bundles, reference patches and the
     salt after a fixed date; anyone can then check them against
     `benchmark/test_metadata/commitments.json`.
  2. **Private leaderboard**: keep the test split private; score submissions
     on request.
  3. **Permanent hold-out**: never publish; release only the commitments.
- [ ] Freeze a version: bump `fininvariant/__init__.py`, `pyproject.toml`,
      `CITATION.cff` (`version`, `date-released`), `codemeta.json`,
      `.zenodo.json` together.
- [ ] `make check smoke bench paper` from a fresh clone in the container;
      every result file has `dirty_inputs: []`.
- [ ] `scripts/verify_claims.py` passes: every number in `paper/` comes from
      `experiments/processed/`.
- [ ] Re-run `scripts/check_release.py` and gitleaks on the release commit.
- [ ] Paper peer-review pass recorded in `docs/review_log.md`.
- [ ] Tag, then create the Zenodo record from the tag; add the DOI to
      CITATION.cff, README and .zenodo.json in a follow-up commit.

## C. Paper submission: blocked

- [ ] Venue chosen; template and anonymisation rules checked before the PDF
      is built.
- [ ] All `TBD` resolved by real results or removed with the claim.
- [ ] Generative-AI use disclosed per venue policy (`docs/ai_use.md`).
