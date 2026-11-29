# Superseded runs

Kept, not deleted, so every run that was made stays on record.

## instrument-2026-11-29-run1

Run from commit eaaee17 immediately after `scripts/validate_tasks.py` had
written `experiments/processed/task_validation.json`. Its provenance block
reports `dirty_inputs: ["xperiments/processed/task_validation.json"]`: a bug
in `experiments/scripts/provenance.py` stripped the leading space of the first
`git status --porcelain` line, so the path lost its first character and
escaped the output-directory exclusion. The only modified file was that
validation output; no input was dirty.

The run was repeated from a clean tree after the parser was fixed. The
measurements of run 1 are kept here for comparison; the paper uses the
repeat.
