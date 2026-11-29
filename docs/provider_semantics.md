# Provider emulator semantics

The emulators in `fininvariant/providers/adapters.py` imitate documented,
public behaviour of three provider families. They contain no provider code.
Every claim below was checked against official documentation on 2026-11-29;
the verbatim quotes and URLs are in
[provider_semantics_sources.md](provider_semantics_sources.md) under the claim
ids given here.

## What each emulator models

| Behaviour | Stripe-like | Paddle-like | PayPal-like |
|---|---|---|---|
| Client idempotency | `idempotency_key` arg (`Idempotency-Key`), replay returns the stored result including errors; reuse with different params errors (S1, S3) | **none**: the API does not support client idempotency keys (P6); services must look up before re-creating | `request_id` (`PayPal-Request-Id`) (Y1) |
| Key retention | 24 h (S2) | n/a | Orders 6 h; refunds 45 days (Y1) |
| Not saved | validation failures (S1) | n/a | (emulated like Stripe-like) |
| Webhook signature | `Stripe-Signature: t=..,v1=HMAC-SHA256(secret, "t.body")` (S4), 300 s tolerance (S5) | `Paddle-Signature: ts=..;h1=HMAC-SHA256(secret, "ts:body")` (P1), 5 s tolerance (P2) | transmission id/time/sig headers; verification via the verify-webhook-signature API (Y2) |
| Ordering | not guaranteed (S6, S15) | not guaranteed (P3) | out-of-order documented for Invoicing webhooks (Y8) |
| Duplicates | possible (S7) | possible (P3) | at-least-once (Y8) |
| Provider retries | up to 3 days (S8) | live: up to 60 attempts over about 2 days (P4) | up to 25 times over 3 days (Y3) |
| Amount encoding | integer minor units; zero-decimal currencies in whole units (S10) | string, lowest denomination (P5) | decimal string `value` + `currency_code` (Y6) |
| Refund limit | total refunds <= charge (S9) | adjustment above remaining rejected with `adjustment_total_amount_above_remaining_allowed`; refunds approved asynchronously; one pending adjustment at a time (P8) | partial refunds up to captured amount (Y5) |
| Capture | manual capture <= authorized (S11) | automatic collection only (emulator scope) | an order captures once (`ORDER_ALREADY_CAPTURED`) |
| Disputes | after (partial) refund (S12) | chargeback adjustment | `CUSTOMER.DISPUTE.CREATED` (Y4) |

## Documented simplifications

These are deliberate and stated in the paper's threats to validity.

1. **PayPal-like signatures use HMAC-SHA256**, not PayPal's RSA certificate
   scheme. The signed message layout `transmission_id|time|webhook_id|crc32(body)`
   and the verify-via-API flow follow Y2; the cryptographic primitive does not.
2. **Retry schedules are compressed** to 60 s, 600 s and 3600 s after a failed
   delivery (three retries) so scenarios stay short. Providers retry for days.
3. **Paddle-like refund approval** always waits 600 s, matching sandbox
   behaviour ("approves all refunds every 10 minutes"). Live auto-approval
   rules (P8) are not modelled.
4. **Stripe three-decimal currencies:** the "last digit must be zero" rule
   could not be confirmed in current documentation (S10, partial) and is not
   enforced. All emulators use ISO 4217 exponents.
5. **PayPal replays** return the stored response; the documentation says a
   replay returns the current status (Y1). For the operations emulated the two
   coincide.
6. One payment object per charge (no separate PaymentIntent/Charge objects in
   the Stripe-like adapter), and no 3-D Secure, payouts, or balance
   transactions.
