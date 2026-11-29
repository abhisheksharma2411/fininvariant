// Exact money arithmetic with BigInt. Amounts are integer minor units.

export const EXPONENT: Record<string, number> = {
  USD: 2, EUR: 2, GBP: 2, JPY: 0, KRW: 0, KWD: 3, BHD: 3,
};

export type Rounding = "half_up" | "half_even" | "floor" | "ceil";

// Round n / d (d > 0) to an integer with the given mode.
export function roundDiv(n: bigint, d: bigint, mode: Rounding): bigint {
  const q = n / d; // truncates toward zero
  const r = n % d;
  if (r === 0n) return q;
  const neg = n < 0n;
  const floor = neg ? q - 1n : q;
  const ceil = floor + 1n;
  if (mode === "floor") return floor;
  if (mode === "ceil") return ceil;
  const twice = 2n * (neg ? -r : r);
  if (twice > d) return neg ? floor : ceil;
  if (twice < d) return neg ? ceil : floor;
  if (mode === "half_up") return neg ? floor : ceil;
  return floor % 2n === 0n ? floor : ceil; // half_even
}

// "19.99" in USD -> 1999n; extra precision rounds half up.
export function toMinor(price: string, currency: string): bigint {
  const exp = EXPONENT[currency];
  if (exp === undefined) throw new Error(`unknown currency ${currency}`);
  const [whole, frac = ""] = price.split(".");
  const digits = BigInt(whole + frac);
  const scale = exp - frac.length;
  if (scale >= 0) return digits * 10n ** BigInt(scale);
  return roundDiv(digits, 10n ** BigInt(-scale), "half_up");
}

export function rate(amount: bigint, bps: number, mode: Rounding): bigint {
  return roundDiv(amount * BigInt(bps), 10000n, mode);
}

// Largest-remainder allocation; ties go to the earlier line.
export function allocate(total: bigint, weights: bigint[]): bigint[] {
  const wsum = weights.reduce((a, b) => a + b, 0n);
  if (wsum === 0n) return weights.map((_, i) => (i === 0 ? total : 0n));
  const base = weights.map((w) => (total * w) / wsum);
  const rem = weights.map((w, i) => ({ r: (total * w) % wsum, i }));
  let short = total - base.reduce((a, b) => a + b, 0n);
  rem.sort((a, b) => (a.r === b.r ? a.i - b.i : a.r > b.r ? -1 : 1));
  for (const { i } of rem) {
    if (short <= 0n) break;
    base[i] += 1n;
    short -= 1n;
  }
  return base;
}
