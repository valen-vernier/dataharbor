select
    'customer' as entity,
    customer_id as natural_key,
    count(*) filter (where is_current) as current_versions
from {{ ref('dim_customer') }}
where customer_id <> 'UNKNOWN'
group by 1, 2
having count(*) filter (where is_current) <> 1

union all

select
    'product' as entity,
    product_id as natural_key,
    count(*) filter (where is_current) as current_versions
from {{ ref('dim_product') }}
where product_id <> 'UNKNOWN'
group by 1, 2
having count(*) filter (where is_current) <> 1
