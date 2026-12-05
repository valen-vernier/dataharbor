with file_versions as (

    select
        product_id,
        sku,
        product_name,
        category,
        base_price,
        cost_price,
        valid_from,
        1 as source_priority
    from {{ ref('stg_files__products') }}

),

api_versions as (

    select
        product_id,
        sku,
        product_name,
        category,
        base_price,
        cast(null as numeric(14, 2)) as cost_price,
        valid_from,
        2 as source_priority
    from {{ ref('stg_api__product_catalog') }}

),

unioned as (

    select * from file_versions
    union all
    select * from api_versions

),

ranked as (

    select
        *,
        row_number() over (
            partition by product_id, valid_from
            order by source_priority, cost_price nulls last
        ) as row_num
    from unioned

)

select
    product_id,
    sku,
    product_name,
    category,
    base_price,
    cost_price,
    valid_from
from ranked
where row_num = 1
