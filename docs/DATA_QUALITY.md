# Data quality

The warehouse checks reconcile facts, dimensions, marts, freshness and ingestion
volume. Results are printed as JSON and persisted to `meta.dq_results`.

Run against the local demo warehouse:

```powershell
python -m ingestion.dq --all
```

The transform URL comes from `DH_TRANSFORM_URL` (default:
`postgresql://dh_transform:transform_pw@localhost:5432/dataharbor`).

## Expected demo result

The generated dataset intentionally contains late-arriving customer orders.
The expected result is therefore one warning, not a fully green run:

```json
{
  "status": "success",
  "counts": {"pass": 13, "warn": 1, "fail": 0}
}
```

### `fact_sales_missing_dimensions`

| Field | Value |
|-------|-------|
| Status | `warn` |
| Observed | `flagged=36 total=3000` |
| Missing customers | `36` |
| Missing products | `0` |
| Expected | `ratio <= 0.01` |
| Actual ratio | `0.012` (1.2%) |

The ratio thresholds are defined in `ingestion.dq.DqThresholds`:

- `missing_rate_warn = 0.01`
- `missing_rate_fail = 0.05`

At 1.2% the check is above the warning threshold but below the failure
threshold, so it reports `warn`. This is the intended behavior for the seeded
defect, not a regression.

The Compose smoke dataset is larger (25,000 order lines / 36 months) and has
the same expected warning at `flagged=276 total=25000` (1.104%). Do not compare
row counts between the two datasets without checking the generator size.

The generator manifest records
`missing_customer_order.count = 22` (orders). Those orders have more than one
line on average, so `core.fact_sales` contains 36 rows whose inferred
`customer_sk` is `-1`. The integration test asserts that the observed missing
customer count is at least the manifest count.

Do not suppress this warning or widen the thresholds to make the demo fully
green. Treat it as a failure if missing products become non-zero, if the ratio
exceeds 5%, or if the warning appears when the seed manifest does not contain
`missing_customer_order`.

## Other checks

The run also covers:

- fact and dimension population/orphans;
- missing exchange rates;
- fact-to-mart revenue reconciliation in ARS and USD;
- latest inventory snapshot reconciliation;
- fact freshness;
- daily ingestion volume anomalies by stage.

The `marts_reconcile_facts` check currently confirms:

- fact revenue (ARS): `175521074.93`
- daily revenue (ARS): `175521074.93`
- product revenue (ARS): `175521074.93`
- fact revenue ARS: `175521074.93`
- currency-mart revenue ARS: `175521074.93`
