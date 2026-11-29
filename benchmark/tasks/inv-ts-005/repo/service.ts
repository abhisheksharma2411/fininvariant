// Invoicing service: customers with prepaid credit, invoices with discounts,
// tax and credit, under the billing policy declared in config.
import { computeInvoice, type LineInput, type Policy } from "./invoice.ts";

type Row = Record<string, any>;
interface Ctx {
  now: number;
  config: Row;
  db: {
    get(t: string, k: string): Row | null;
    put(t: string, k: string, r: Row): void;
    scan(t: string): [string, Row][];
  };
}

const key = (tenant: string, id: string) => `${tenant}/${id}`;

export function handle(msg: Row, ctx: Ctx): Row {
  if (msg.kind !== "api") return { status: 200 };
  const a = msg.args;
  switch (msg.op) {
    case "create_customer": return createCustomer(a, ctx);
    case "create_invoice": return createInvoice(a, ctx);
    case "add_line": return addLine(a, ctx);
    case "pay_invoice": return payInvoice(a, ctx);
    case "void_invoice": return voidInvoice(a, ctx);
    default: return { status: 404 };
  }
}

function createCustomer(a: Row, ctx: Ctx): Row {
  const k = key(a.tenant, a.customer_id);
  if (ctx.db.get("customers", k)) return { status: 200 };
  ctx.db.put("customers", k, {
    id: a.customer_id, tenant: a.tenant, currency: a.currency, credit_balance: a.credit_balance ?? 0,
  });
  return { status: 201 };
}

function price(inv: Row, lines: LineInput[], balance: number, ctx: Ctx): Row {
  const policy = ctx.config.billing_policy as Policy;
  const inputs = {
    lines, percent_off_bps: inv.inputs.percent_off_bps, amount_off: inv.inputs.amount_off,
    tax_rate_bps: inv.inputs.tax_rate_bps, credit_balance: balance,
  };
  const t = computeInvoice(lines, inv.currency, policy, inputs);
  return { ...inv, inputs, ...t };
}

function createInvoice(a: Row, ctx: Ctx): Row {
  const k = key(a.tenant, a.invoice_id);
  if (ctx.db.get("invoices", k)) return { status: 200 };
  const ck = key(a.tenant, a.customer_id);
  const customer = ctx.db.get("customers", ck);
  if (!customer || customer.currency !== a.currency) return { status: 400 };
  const balance = a.apply_credit ? customer.credit_balance : 0;
  const draft = {
    id: a.invoice_id, tenant: a.tenant, customer_id: a.customer_id, currency: a.currency,
    status: "open", created: ctx.now,
    inputs: { percent_off_bps: a.percent_off_bps ?? 0, amount_off: a.amount_off ?? 0,
              tax_rate_bps: a.tax_rate_bps ?? 0, apply_credit: !!a.apply_credit },
  };
  const inv = price(draft, a.lines, balance, ctx);
  customer.credit_balance -= inv.credit_applied;
  ctx.db.put("customers", ck, customer);
  ctx.db.put("invoices", k, inv);
  return { status: 201, body: inv };
}

function addLine(a: Row, ctx: Ctx): Row {
  const k = key(a.tenant, a.invoice_id);
  const inv = ctx.db.get("invoices", k);
  if (!inv) return { status: 404 };
  if (inv.status !== "open") return { status: 409, body: { error: "invoice is not open" } };
  const ck = key(inv.tenant, inv.customer_id);
  const customer = ctx.db.get("customers", ck)!;
  // Return the credit applied so far, then re-price with the current balance.
  customer.credit_balance += inv.credit_applied;
  const balance = inv.inputs.apply_credit ? customer.credit_balance : 0;
  const lines = [...inv.inputs.lines, a.line];
  const next = price({ ...inv, inputs: { ...inv.inputs } }, lines, balance, ctx);
  customer.credit_balance -= next.credit_applied;
  ctx.db.put("customers", ck, customer);
  ctx.db.put("invoices", k, next);
  return { status: 200, body: next };
}

function payInvoice(a: Row, ctx: Ctx): Row {
  const k = key(a.tenant, a.invoice_id);
  const inv = ctx.db.get("invoices", k);
  if (!inv) return { status: 404 };
  if (inv.status === "paid") return { status: 200, body: inv };
  if (inv.status !== "open") return { status: 409 };
  inv.status = "paid";
  inv.paid_at = ctx.now;
  ctx.db.put("invoices", k, inv);
  return { status: 200, body: inv };
}

function voidInvoice(a: Row, ctx: Ctx): Row {
  const k = key(a.tenant, a.invoice_id);
  const inv = ctx.db.get("invoices", k);
  if (!inv) return { status: 404 };
  if (inv.status === "void") return { status: 200 };
  if (inv.status !== "open") return { status: 409 };
  const ck = key(inv.tenant, inv.customer_id);
  const customer = ctx.db.get("customers", ck)!;
  customer.credit_balance += inv.credit_applied;
  ctx.db.put("customers", ck, customer);
  inv.status = "void";
  ctx.db.put("invoices", k, inv);
  return { status: 200 };
}
