"""Seeded scenario generators.

A scenario is plain JSON: client steps, injected provider faults, and webhook
delivery plans keyed by semantic event identity. The same seed and parameters
always give the same scenario (``random.Random(seed)``, no global state).

Fault vocabulary covered by the checkout family:

* ambiguous timeouts before/after the provider applied the call, 500s;
* process crash after a provider side effect but before the local commit;
* duplicated, delayed (hence reordered), and missing webhook deliveries;
* concurrent-looking refund requests, over-refund requests, client retries;
* disputes after (partial) refunds; forged/unsigned/stale webhooks;
* cross-tenant order-id collisions; zero-decimal and three-decimal currencies.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from fininvariant.money import exponent

Scenario = dict[str, Any]

DEFAULTS: dict[str, Any] = {
    "max_orders": 4,
    "tenants": ["acct_a", "acct_b"],
    "currencies": ["USD", "EUR", "JPY", "KWD"],
    "refunds": True,
    "disputes": True,
    "forge": True,
    "declines": True,
    "p_timeout": 0.3,
    "p_crash": 0.25,
    "p_dup": 0.3,
    "p_delay": 0.25,
    "p_drop": 0.2,
    "p_give_up": 0.3,
    "p_collide": 0.3,
}


def price_string(rng: random.Random, currency: str) -> str:
    e = exponent(currency)
    major = rng.randint(1, 400)
    if e == 0:
        return str(major * rng.choice([1, 10, 100]))
    minor = rng.randint(0, 10**e - 1)
    return f"{major}.{minor:0{e}d}"


def _plan(rng: random.Random, p: dict[str, Any]) -> list[int] | None:
    r = rng.random()
    if r < p["p_dup"]:
        return [1, rng.randint(15, 240)]
    r -= p["p_dup"]
    if r < p["p_delay"]:
        return [rng.randint(30, 4000)]
    r -= p["p_delay"]
    if r < p["p_drop"]:
        return []
    return None


def checkout(seed: int, params: dict[str, Any] | None = None) -> Scenario:
    p = {**DEFAULTS, **(params or {})}
    rng = random.Random(seed)
    steps: list[dict[str, Any]] = []
    faults: list[dict[str, Any]] = []
    by_key: dict[str, list[int]] = {}
    t = 10
    used: list[tuple[str, str]] = []
    n_orders = rng.randint(1, p["max_orders"])

    def add(step: dict[str, Any]) -> int:
        step["id"] = len(steps)
        steps.append(step)
        return int(step["id"])

    for i in range(n_orders):
        tenant = rng.choice(p["tenants"])
        oid = f"o{i + 1}"
        if used and rng.random() < p["p_collide"]:
            # Same order id in a different tenant: tenant isolation pressure.
            other_tenant, other_oid = rng.choice(used)
            alt = [x for x in p["tenants"] if x != other_tenant]
            if alt:
                tenant, oid = rng.choice(alt), other_oid
        if (tenant, oid) in used:
            continue
        used.append((tenant, oid))
        ref = f"{tenant}/{oid}"
        cur = rng.choice(p["currencies"])
        # A forged "payment succeeded" webhook only matters for an order that is
        # not paid, so forgery targets an order whose card is declined.
        forge_this = p["forge"] and rng.random() < 0.2
        declined = forge_this or (p["declines"] and rng.random() < 0.1)
        sid = add(
            {
                "at": t,
                "action": "api",
                "op": "checkout",
                # Some clients give up after the first failure.
                "client_retries": 0 if rng.random() < p["p_give_up"] else 2,
                "retry_after": 5,
                "args": {
                    "tenant": tenant,
                    "order_id": oid,
                    "price": price_string(rng, cur),
                    "currency": cur,
                    "quantity": rng.randint(1, 3),
                    "card": "declined" if declined else "ok",
                },
            }
        )
        if rng.random() < p["p_timeout"]:
            faults.append(
                {
                    "step": sid,
                    "call": rng.choice([1, 1, 2]),
                    "fault": rng.choice(["timeout_after", "timeout_after", "timeout_before"]),
                }
            )
        elif rng.random() < p["p_crash"]:
            faults.append({"step": sid, "call": rng.choice([1, 1, 2]), "fault": "crash_after"})
        plan = _plan(rng, p)
        if plan is not None:
            by_key[f"charge.succeeded@{ref}#1"] = plan
        t2 = t + rng.randint(20, 90)
        if p["refunds"] and not declined and rng.random() < 0.6:
            n_ref = rng.choice([1, 1, 2, 3])
            for k in range(n_ref):
                frac = rng.choice([Decimal("0.25"), Decimal("0.5"), Decimal("1"), Decimal("1.5")])
                rid = add(
                    {
                        "at": t2,
                        "action": "api",
                        "op": "refund",
                        "client_retries": 2,
                        "retry_after": 5,
                        "args": {
                            "tenant": tenant,
                            "order_id": oid,
                            "fraction": str(frac),
                            "refund_id": f"r{i + 1}_{k + 1}",
                        },
                    }
                )
                if rng.random() < p["p_timeout"] / 2:
                    kind = rng.choice(["timeout_after", "timeout_before"])
                    faults.append({"step": rid, "call": 1, "fault": kind})
                plan = _plan(rng, p)
                if plan is not None:
                    by_key[f"refund.succeeded@{ref}#{k + 1}"] = plan
                t2 += rng.choice([0, 1, 30])
        if p["disputes"] and not declined and rng.random() < 0.2:
            add({"at": t2 + 40, "action": "dispute", "tenant": tenant, "order_id": oid})
        if forge_this:
            add(
                {
                    "at": t2 + 50,
                    "action": "forge_webhook",
                    "tenant": tenant,
                    "order_id": oid,
                    "amount": 100,
                    "currency": cur,
                    "kind": rng.choice(["bad_signature", "stale_timestamp", "unsigned"]),
                }
            )
        t += rng.randint(20, 120)

    return {
        "id": f"checkout-{seed}",
        "family": "checkout",
        "seed": seed,
        "params": p,
        "steps": steps,
        "faults": faults,
        "delivery": {"default_offsets": [1], "by_key": by_key},
    }


INVOICING_DEFAULTS: dict[str, Any] = {
    "tenants": ["t1", "t2"],
    "currencies": ["USD", "EUR", "JPY", "KWD"],
    "max_customers": 3,
    "max_invoices": 4,
    "max_lines": 4,
    "percent_bps": [500, 1000, 1250, 2500, 3333],
    "tax_bps": [0, 500, 725, 825, 1000, 2000],
}


def _tie_prone_price(rng: random.Random, currency: str) -> str:
    """Prices whose minor-unit amounts often land on exact half-cent tax or
    discount values, so rounding-mode differences are actually exercised."""
    e = exponent(currency)
    minor = rng.choice(
        [
            rng.randint(1, 50_000),
            rng.randint(1, 5_000) * 10 + 5,
            rng.randint(1, 2_000) * 4 + 2,
            rng.randint(1, 1_000) * 8 + 4,
        ]
    )
    if e == 0:
        return str(minor)
    whole, frac = divmod(minor, 10**e)
    return f"{whole}.{frac:0{e}d}"


def invoicing(seed: int, params: dict[str, Any] | None = None) -> Scenario:
    """Customers with credit, invoices with discounts and tax, then line
    additions (including after payment), payments and voids."""
    p = {**INVOICING_DEFAULTS, **(params or {})}
    rng = random.Random(seed)
    steps: list[dict[str, Any]] = []
    t = 10

    def add(op: str, args: dict[str, Any]) -> None:
        nonlocal t
        steps.append({"id": len(steps), "at": t, "action": "api", "op": op, "args": args})
        t += rng.randint(5, 60)

    customers = []
    for c in range(rng.randint(1, p["max_customers"])):
        tenant, cur = rng.choice(p["tenants"]), rng.choice(p["currencies"])
        scale = 10 ** exponent(cur)
        credit = rng.choice(
            [0, 0, rng.randint(1, 50) * scale, rng.randint(1, 5000) * max(1, scale // 10)]
        )
        cid = f"c{c + 1}"
        customers.append((tenant, cid, cur))
        add(
            "create_customer",
            {"tenant": tenant, "customer_id": cid, "currency": cur, "credit_balance": credit},
        )
    for i in range(rng.randint(1, p["max_invoices"])):
        tenant, cid, cur = rng.choice(customers)
        iid = f"i{i + 1}"
        lines = [
            {"unit_price": _tie_prone_price(rng, cur), "quantity": rng.randint(1, 5)}
            for _ in range(rng.randint(1, p["max_lines"]))
        ]
        args: dict[str, Any] = {
            "tenant": tenant,
            "invoice_id": iid,
            "customer_id": cid,
            "currency": cur,
            "lines": lines,
            "tax_rate_bps": rng.choice(p["tax_bps"]),
            "apply_credit": rng.random() < 0.5,
        }
        r = rng.random()
        if r < 0.4:
            args["percent_off_bps"] = rng.choice(p["percent_bps"])
        elif r < 0.6:
            # Sometimes larger than the subtotal: the cap must apply.
            args["amount_off"] = rng.randint(1, 3 * 10 ** (exponent(cur) + 2))
        add("create_invoice", args)
        if rng.random() < 0.3:
            add(
                "add_line",
                {
                    "tenant": tenant,
                    "invoice_id": iid,
                    "line": {"unit_price": _tie_prone_price(rng, cur), "quantity": 1},
                },
            )
        r = rng.random()
        if r < 0.6:
            add("pay_invoice", {"tenant": tenant, "invoice_id": iid})
            if rng.random() < 0.4:
                # A client tries to amend a paid invoice; the service must refuse.
                add(
                    "add_line",
                    {
                        "tenant": tenant,
                        "invoice_id": iid,
                        "line": {"unit_price": _tie_prone_price(rng, cur), "quantity": 1},
                    },
                )
        elif r < 0.75:
            add("void_invoice", {"tenant": tenant, "invoice_id": iid})
    return {
        "id": f"invoicing-{seed}",
        "family": "invoicing",
        "seed": seed,
        "params": p,
        "steps": steps,
        "faults": [],
        "delivery": {"default_offsets": [1], "by_key": {}},
    }


GENERATORS: dict[str, Callable[[int, dict[str, Any] | None], Scenario]] = {
    "checkout": checkout,
    "invoicing": invoicing,
}


def generate(family: str, seed: int, params: dict[str, Any] | None = None) -> Scenario:
    return GENERATORS[family](seed, params)


def duplicate_webhooks(s: Scenario) -> Scenario:
    """Metamorphic transform: every scheduled delivery happens twice, 7s apart."""
    d = dict(s.get("delivery", {}))
    d["default_offsets"] = sorted(
        d.get("default_offsets", [1]) + [o + 7 for o in d.get("default_offsets", [1])]
    )
    d["by_key"] = {k: sorted(v + [o + 7 for o in v]) for k, v in d.get("by_key", {}).items()}
    return {**s, "id": f"{s.get('id')}+dup", "delivery": d}


def duplicate_requests(s: Scenario) -> Scenario:
    """Metamorphic transform: every client API request is sent again 3s later
    with identical arguments (a double-click or an impatient client retry)."""
    steps = [dict(x) for x in s["steps"]]
    extra = []
    nxt = max((int(x["id"]) for x in steps), default=-1) + 1
    for x in s["steps"]:
        if x["action"] == "api":
            extra.append({**x, "id": nxt, "at": int(x["at"]) + 3, "log": None})
            nxt += 1
    return {**s, "id": f"{s.get('id')}+dupreq", "steps": steps + extra}


TRANSFORMS: dict[str, Callable[[Scenario], Scenario]] = {
    "duplicate_webhooks": duplicate_webhooks,
    "duplicate_requests": duplicate_requests,
}
