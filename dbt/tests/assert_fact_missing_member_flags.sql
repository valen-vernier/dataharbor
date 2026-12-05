select
    order_line_id,
    'customer' as dimension,
    customer_sk,
    is_missing_customer as missing_flag
from {{ ref('fact_sales') }}
where (customer_sk = -1) <> is_missing_customer

union all

select
    order_line_id,
    'product' as dimension,
    product_sk,
    is_missing_product as missing_flag
from {{ ref('fact_sales') }}
where (product_sk = -1) <> is_missing_product
