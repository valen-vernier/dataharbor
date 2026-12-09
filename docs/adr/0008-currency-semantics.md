# ADR 0008 - Use ARS for unqualified revenue and margin metrics

- **Status**: accepted
- **Date**: 2026-12-08

## Context

Orders can be denominated in ARS or USD. `core.fact_sales.net_amount` and
`gross_amount` are transaction-currency measures, while `amount_ars` and
`amount_usd` are converted measures. Aggregating `net_amount` across currencies
produces a meaningless mixed-currency total. Product cost is stored in ARS, so
subtracting it from a transaction-currency `net_amount` also produced invalid
margins for USD orders.

The previous marts exposed that mixed calculation under the unqualified name
`revenue`, and `margin` was affected by the same defect. The mixed total looked
close to the ARS total only because most lines were denominated in ARS; it hid
the USD contribution instead of measuring it.

## Decision

- `core.fact_sales.cost_amount` and `margin_amount` are ARS. The cost is
  `quantity * dim_product.cost_price`, and the margin is
  `amount_ars - cost_amount`.
- Transaction-currency `gross_amount` and `net_amount` remain available for
  line-level reconciliation, but must not be summed across currencies.
- Every unqualified revenue or margin metric in `marts` is ARS. This includes
  `revenue`, `gross_revenue`, `cost`, `margin`, `avg_ticket`, and
  `avg_unit_cost`.
- `revenue_ars` is retained as an explicit alias of `revenue`; `revenue_usd`
  remains the USD measure. Currency-specific mart columns state their unit in
  the name.
- The generator is not rescaled: the observed per-currency prices are plausible.
  The defect was in aggregation semantics, not price magnitude.

## Consequences

- Daily, monthly, product, ABC, RFM, and BI totals are additive in ARS.
- USD-denominated revenue is visible through `revenue_usd` and
  `mart_sales_currency`, not hidden in a mixed total.
- Margin percentages compare ARS revenue with ARS cost.
- dbt reconciliation tests, the independent golden calculation, and BI cards
  must use `amount_ars`/`margin_amount` for unqualified revenue/margin totals.
