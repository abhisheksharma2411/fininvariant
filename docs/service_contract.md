# Service contract

What a system under test must look like for FinInvariant to exercise it.

## Entry point

* Python: `service.py` defining `handle(msg, ctx) -> dict`.
* TypeScript: `service.ts` exporting `function handle(msg, ctx)`; Node.js >= 22.18
  (built-in type stripping, no build step).

The harness runs the service in a subprocess through a driver
(`fininvariant/runtime/py_driver.py`, `ts_driver.mjs`) and talks to it over a
JSON-lines protocol. The service never opens a network connection.

## Messages

| `msg.kind` | Fields | Meaning |
|---|---|---|
| `api` | `op`, `args`, `attempt` | a client request (checkout, refund, create_invoice, ...) |
| `webhook` | `provider`, `headers`, `body` (raw string) | a provider notification, possibly duplicated, late, forged |
| `tick` | `job`, `args` | a scheduled job (reconcile, renew, dunning) |

Return `{"status": <http status>, "body": ...}`. A webhook answered with a
non-2xx status, or a crash, is retried by the provider on its schedule.

## Context

| Member | Meaning |
|---|---|
| `ctx.now` | simulated Unix time (seconds, UTC) |
| `ctx.config` | the task's runtime configuration (secrets, tenants, billing policy) |
| `ctx.db.get/put/delete/scan/next_id` (`nextId` in TS) | the service's database |
| `ctx.provider.call(method, args)` | the provider emulator API; raises `ProviderError` or `ProviderTimeout` |

Every inbound message is one database transaction. It commits when `handle`
returns, rolls back if it raises, and is lost if the harness injects a crash
after a provider side effect. The harness snapshots the committed database
directly; the service cannot report a different state.

## Local tables read by the invariant library

Only tables named by a task's capabilities need to exist.

| Table (key) | Required fields |
|---|---|
| `orders` (`<tenant>/<order id>`) | `id`, `tenant`, `order_ref`, `amount` (minor units), `currency`, `status` in pending, paid, partially_refunded, refunded, failed, canceled; `charge_id`, `refunded_amount`, `disputed` |
| `invoices` | `id`, `tenant`, `currency`, `status` in draft, open, paid, void; `inputs` (`lines`, `percent_off_bps`, `amount_off`, `tax_rate_bps`, `credit_balance`); `lines[*].amount`, `subtotal`, `discount`, `tax`, `total`, `credit_applied`, `amount_due`; subscription invoices add `kind` (renewal, proration, usage), `subscription_id`, `period_start`, `period_end`, `period_key`, `proration_inputs` |
| `customers` | `id`, `tenant`, `currency`, `credit_balance` |
| `subscriptions` | `id`, `tenant`, `status` in trialing, active, past_due, paused, canceled; `price`, `currency`, `anchor_day`, `current_period_start`, `current_period_end`, `cancel_at_period_end`, `canceled_at`, `trial_end` |
| `usage_periods` | `subscription_id`, `period_start`, `period_end`, `quantity`, `unit_amount`, `currency` |
| `payment_attempts` | `invoice_id`, `subscription_id`, `at`, `outcome`, `amount`, `currency` |
| `ledger_entries` | `id`, `tenant`, `txn_id`, `account`, `amount` (signed: debit +, credit -), `currency`, `status`, optional `charge_id` |

All amounts are integers in the currency's minor unit (ISO 4217 exponent).
