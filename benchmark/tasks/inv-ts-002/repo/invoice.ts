// Invoice computation under the declared billing policy (config.billing_policy).
import { allocate, rate, toMinor, type Rounding } from "./money.ts";

export interface Policy {
  discount_before_tax: boolean;
  rounding: Rounding;
  rounding_level: "line" | "invoice";
}

export interface LineInput { unit_price: string; quantity: number }

export interface Totals {
  lines: { unit_price: string; quantity: number; amount: number }[];
  subtotal: number; discount: number; tax: number; total: number;
  credit_applied: number; amount_due: number;
}

export function computeInvoice(
  lines: LineInput[], currency: string, policy: Policy,
  opts: { percent_off_bps?: number; amount_off?: number; tax_rate_bps?: number; credit_balance?: number },
): Totals {
  const amounts = lines.map((l) => toMinor(l.unit_price, currency) * BigInt(l.quantity));
  const subtotal = amounts.reduce((a, b) => a + b, 0n);
  const pct = opts.percent_off_bps ?? 0;
  let discount: bigint;
  let lineDisc: bigint[];
  if (pct) {
    if (policy.rounding_level === "line") {
      lineDisc = amounts.map((a) => rate(a, pct, policy.rounding));
      discount = lineDisc.reduce((a, b) => a + b, 0n);
    } else {
      discount = rate(subtotal, pct, policy.rounding);
      lineDisc = allocate(discount, amounts);
    }
  } else {
    const off = BigInt(opts.amount_off ?? 0);
    discount = off < subtotal ? off : subtotal;
    lineDisc = allocate(discount, amounts);
  }
  if (discount > subtotal) discount = subtotal;

  const bases = policy.discount_before_tax ? amounts.map((a, i) => a - lineDisc[i]) : amounts;
  const taxRate = opts.tax_rate_bps ?? 0;
  let tax: bigint;
  if (policy.rounding_level === "line" || bases.length > 1) {
    tax = bases.map((b) => rate(b, taxRate, policy.rounding)).reduce((a, b) => a + b, 0n);
  } else {
    tax = rate(bases.reduce((a, b) => a + b, 0n), taxRate, policy.rounding);
  }

  const total = subtotal - discount + tax;
  const balance = BigInt(opts.credit_balance ?? 0);
  let credit = balance < total ? balance : total;
  if (credit < 0n) credit = 0n;
  return {
    lines: lines.map((l, i) => ({ unit_price: l.unit_price, quantity: l.quantity, amount: Number(amounts[i]) })),
    subtotal: Number(subtotal), discount: Number(discount), tax: Number(tax), total: Number(total),
    credit_applied: Number(credit), amount_due: Number(total - credit),
  };
}
