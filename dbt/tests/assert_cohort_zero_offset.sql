select
    cohort_month,
    cohort_size,
    retained_customers
from {{ ref('mart_cohort_retention') }}
where month_offset = 0 and retained_customers <> cohort_size
