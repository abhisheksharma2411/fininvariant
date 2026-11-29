This service takes payments for orders of several merchants (tenants)
through one payment provider, selected by `config["provider"]`
(Stripe-like, Paddle-like or PayPal-like; see providers.py). It handles
checkout and refund requests, provider webhooks, and a periodic
`reconcile` job.

Clients retry a request after a 5xx response or a timeout. The provider can
time out after it has already acted, the process can crash after a
provider call and before its database write commits, and webhooks can
arrive late, more than once, out of order, or never. Webhooks that are not
authentically signed must be ignored.

Required behaviour: a customer is charged at most once per order and for
exactly the order amount in the currency's minor units; an order's
status and refunded amount always agree with what the provider actually
did once all events and the reconcile job have run; refunds never exceed
what was captured; disputes are recorded on the order; one tenant's
events never change another tenant's orders.
