// Unit tests for the invoicing service (node --test).
import { test } from "node:test";
import assert from "node:assert/strict";
import { handle } from "../service.ts";

function fakeCtx() {
  const tables: Record<string, Record<string, any>> = {};
  const clone = (x: any) => (x == null ? null : JSON.parse(JSON.stringify(x)));
  return {
    now: 1000,
    config: { billing_policy: { discount_before_tax: true, rounding: "half_even", rounding_level: "invoice" } },
    db: {
      get: (t: string, k: string) => clone(tables[t]?.[k]),
      put: (t: string, k: string, r: any) => { (tables[t] ??= {})[k] = clone(r); },
      scan: (t: string) => Object.entries(tables[t] ?? {}),
    },
  };
}

const api = (ctx: any, op: string, args: any) => handle({ kind: "api", op, args }, ctx);

function setup(credit = 0, currency = "USD") {
  const ctx = fakeCtx();
  api(ctx, "create_customer", { tenant: "t1", customer_id: "c1", currency, credit_balance: credit });
  return ctx;
}

test("invoice totals with discount and tax", () => {
  const ctx = setup();
  const r = api(ctx, "create_invoice", {
    tenant: "t1", invoice_id: "i1", customer_id: "c1", currency: "USD",
    lines: [{ unit_price: "10.00", quantity: 3 }], percent_off_bps: 1000, tax_rate_bps: 800,
  });
  assert.equal(r.status, 201);
  assert.equal(r.body.subtotal, 3000);
  assert.equal(r.body.discount, 300);
  assert.equal(r.body.tax, 216);
  assert.equal(r.body.total, 2916);
});

test("zero-decimal currency", () => {
  const ctx = setup(0, "JPY");
  const r = api(ctx, "create_invoice", {
    tenant: "t1", invoice_id: "i1", customer_id: "c1", currency: "JPY",
    lines: [{ unit_price: "1200", quantity: 2 }],
  });
  assert.equal(r.body.total, 2400);
});

test("credit is applied and deducted from the customer", () => {
  const ctx = setup(500);
  const r = api(ctx, "create_invoice", {
    tenant: "t1", invoice_id: "i1", customer_id: "c1", currency: "USD",
    lines: [{ unit_price: "20.00", quantity: 1 }], apply_credit: true,
  });
  assert.equal(r.body.credit_applied, 500);
  assert.equal(r.body.amount_due, 1500);
  assert.equal(ctx.db.get("customers", "t1/c1").credit_balance, 0);
});

test("add a line to an open invoice", () => {
  const ctx = setup();
  api(ctx, "create_invoice", { tenant: "t1", invoice_id: "i1", customer_id: "c1", currency: "USD",
                               lines: [{ unit_price: "5.00", quantity: 1 }] });
  const r = api(ctx, "add_line", { tenant: "t1", invoice_id: "i1", line: { unit_price: "2.50", quantity: 2 } });
  assert.equal(r.status, 200);
  assert.equal(r.body.subtotal, 1000);
});

test("pay is idempotent and void returns credit", () => {
  const ctx = setup(300);
  api(ctx, "create_invoice", { tenant: "t1", invoice_id: "i1", customer_id: "c1", currency: "USD",
                               lines: [{ unit_price: "9.00", quantity: 1 }], apply_credit: true });
  assert.equal(api(ctx, "pay_invoice", { tenant: "t1", invoice_id: "i1" }).body.status, "paid");
  assert.equal(api(ctx, "pay_invoice", { tenant: "t1", invoice_id: "i1" }).status, 200);
  api(ctx, "create_invoice", { tenant: "t1", invoice_id: "i2", customer_id: "c1", currency: "USD",
                               lines: [{ unit_price: "1.00", quantity: 1 }], apply_credit: true });
  api(ctx, "void_invoice", { tenant: "t1", invoice_id: "i2" });
  assert.equal(ctx.db.get("customers", "t1/c1").credit_balance, 0);
});
