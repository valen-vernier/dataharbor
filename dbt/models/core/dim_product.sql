with versions as (

    select * from {{ ref('stg_products__versions') }}

),

ordered as (

    select
        product_id,
        sku,
        product_name,
        category,
        base_price,
        cost_price,
        valid_from,
        lead(valid_from) over (
            partition by product_id
            order by valid_from
        ) as next_valid_from
    from versions

),

scd as (

    select
        {{ surrogate_key_int(["'product'", "product_id", "valid_from"]) }} as product_sk,
        product_id,
        sku,
        product_name,
        category,
        base_price,
        cost_price,
        valid_from,
        case
            when next_valid_from is null then '9999-12-31'::date
            else (next_valid_from - interval '1 day')::date
        end as valid_to,
        next_valid_from is null as is_current
    from ordered

)

select * from scd

union all

select
    -1 as product_sk,
    'UNKNOWN' as product_id,
    'UNKNOWN' as sku,
    'Unknown Product' as product_name,
    'Unknown' as category,
    0::numeric(14, 2) as base_price,
    0::numeric(14, 2) as cost_price,
    '1900-01-01'::date as valid_from,
    '9999-12-31'::date as valid_to,
    true as is_current
