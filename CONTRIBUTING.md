# Contributing

Thanks for your interest. The project is pre-release research software.

* Run `make check` (format, lint, types, tests) before opening a pull request.
* New invariants go in `benchmark/invariants/` and must validate
  (`fininvariant validate`) and come with a checker test.
* New tasks must pass `python scripts/validate_tasks.py`: the starter fails,
  the reference passes every applicable invariant on every evaluation scenario,
  and public tests pass on both.
* Never add held-out material (test-split tasks, salts, reference patches) to
  git. See docs/heldout_policy.md.
* Disclose generative-AI assistance in the pull request and in task provenance.
* Sign off commits (`git commit -s`) to certify the Developer Certificate of
  Origin.
