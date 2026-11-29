# Use of generative AI

This project was built with substantial assistance from a coding agent:
Claude Code with the model `claude-opus-5-5` (Anthropic), working under the
direction of the author, Abhishek Sharma, who reviewed the output and is
responsible for it.

What the assistant did:

* drafted framework code, tests, invariant specifications, documentation and
  the manuscript skeleton;
* authored the benchmark's service families, the seeded defects, the public
  unit tests and the reference solutions (every task manifest records this in
  `provenance.llm_assistance`);
* ran two research sub-agents: one compiled the literature review, verifying
  each reference against arXiv, Crossref/doi.org or the publisher; one checked
  emulator behaviour against official provider documentation, quoting each
  source. Their outputs are `docs/literature_review.md`,
  `docs/citation_verification.csv` and `docs/provider_semantics_sources.md`.

Consequences stated in the paper:

* **Contamination risk.** Defects written by one model family may be easier
  or harder for that family to repair. Model results will be reported per
  model family, and the paper will not claim that a Claude model's
  performance generalises.
* **Author knowledge of the defects.** The public unit tests were written with
  the defect known (research_protocol.md, RQ1 threat).

No language model is used to grade any result.
