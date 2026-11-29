# Dataset card: FinInvariant generated scenarios and results

## What the data is

Three kinds of data, all synthetic:

1. **Scenarios**: event histories produced by seeded generators in
   `fininvariant/generators/scenarios.py` (checkout family: orders, payments,
   refunds, webhooks, faults; invoicing family: customers, credits, invoices,
   discounts, tax, line edits). A scenario is a pure function of
   (generator, parameters, seed); it is regenerated, not stored.
2. **Traces**: the records a service and the emulators emit while a scenario
   runs (`fininvariant/trace.py`). Regenerated on demand.
3. **Results**: per-task validation and instrument measurements under
   `experiments/raw/` and `experiments/processed/`, each with a provenance
   block (commit, dirty inputs, Python and Node versions, platform, UTC time).

## Personal and financial data

None. Customer, order, tenant and charge identifiers are generated strings
(`c1`, `o3`, `acct_a`). Card numbers, names, addresses and e-mail addresses do
not occur. No real payment provider is contacted; the Stripe-like,
Paddle-like and PayPal-like emulators run in-process. Amounts are generated
integers in ISO 4217 minor units.

## Collection process

No collection. Generators were written by the author with Claude Code
assistance (`docs/ai_use.md`). Generator fault triggers were
written together with the task defects, so detection rates reflect that
co-design. Distributions are set per family, except that task pay-py-008
enables disputes through a per-task override (`docs/benchmark_card.md`).

## Seeds

| Purpose | Seeds | Public? |
|---|---|---|
| Discovery (repair loop) | 0-39 | yes |
| Fresh gate | 10000-10039 | yes |
| Dev evaluation | sha256(`fininvariant-dev-eval-v1:<task>:<i>`), first 4 bytes | derivable |
| Test evaluation | sha256(`<private salt>:<task>:<i>`) | no; salt hash committed |

## Held-out results

Per-task results for the test split are kept in `private/` (not tracked).
Only aggregates are published. See `docs/heldout_policy.md`.

## License

CC BY 4.0 (`LICENSE-DATA`). Generator code is Apache-2.0.

## Known biases

The generators encode the author's model of failure (documented in
`docs/provider_semantics.md` and the paper's failure model). Faults outside
that model (database partitions, intra-process concurrency, undocumented
provider behaviour) are never generated, so their absence from results is a
property of the generator, not of the services.
