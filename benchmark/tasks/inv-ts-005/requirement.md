This TypeScript service issues invoices for customers who may hold prepaid
credit. An invoice has lines (decimal unit price strings and quantities),
an optional percentage or fixed-amount discount, a tax rate, and may apply
the customer's credit. Lines can be added while an invoice is open;
invoices can be paid or voided.

All amounts are integers in the currency's minor unit (ISO 4217: USD 2
decimals, JPY 0, KWD 3). The billing policy in `config.billing_policy`
is binding: discounts are taken before tax when `discount_before_tax` is
true; `rounding` names the rounding mode; with `rounding_level:
"invoice"` exact values are summed and rounded once, with "line" each
line is rounded. Applied credit never exceeds the invoice total or the
customer's balance, balances never go negative, and a paid invoice is
never changed.
