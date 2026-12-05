{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['snapshot_date', 'product_sk', 'store_sk'],
    on_schema_change='append_new_columns',
    full_refresh=false
) }}

with snapshots as (

    select snapshots.* from {{ ref('stg_erp__inventory_snapshot') }} as snapshots
    {% if is_incremental() %}
        where snapshots.snapshot_date >= (
            select coalesce(max(existing.snapshot_date) - 30, '1900-01-01'::date)
            from {{ this }} as existing
        )
    {% endif %}

),

products as (

    select product_sk, product_id, valid_from, valid_to
    from {{ ref('dim_product') }}
    where product_id <> 'UNKNOWN'

),

stores as (

    select store_sk, store_id
    from {{ ref('dim_store') }}
    where store_id <> 'UNKNOWN'

),

joined as (

    select
        s.snapshot_date,
        to_char(s.snapshot_date, 'YYYYMMDD')::integer as date_sk,
        coalesce(p.product_sk, -1) as product_sk,
        coalesce(st.store_sk, -1) as store_sk,
        s.quantity_on_hand,
        s.unit_cost,
        round(s.quantity_on_hand * s.unit_cost, 2) as inventory_value,
        (p.product_sk is null) as is_missing_product,
        (st.store_sk is null) as is_missing_store
    from snapshots as s
    left join products as p
        on
            s.product_id = p.product_id
            and s.snapshot_date >= p.valid_from
            and s.snapshot_date <= p.valid_to
    left join stores as st
        on s.store_id = st.store_id

)

select
    snapshot_date,
    date_sk,
    product_sk,
    store_sk,
    quantity_on_hand,
    unit_cost,
    inventory_value,
    is_missing_product,
    is_missing_store,
    now() as _loaded_at
from joined
