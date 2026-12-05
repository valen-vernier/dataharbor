{{ config(materialized='table', tags=['marts']) }}

with snapshots as (

    select
        f.snapshot_date,
        p.product_id,
        st.store_id,
        f.quantity_on_hand,
        f.unit_cost,
        f.inventory_value
    from {{ ref('fact_inventory_snapshot') }} as f
    inner join {{ ref('dim_product') }} as p
        on f.product_sk = p.product_sk
    inner join {{ ref('dim_store') }} as st
        on f.store_sk = st.store_sk
    where p.product_id <> 'UNKNOWN' and st.store_id <> 'UNKNOWN'

),

ranked as (

    select
        s.snapshot_date,
        s.product_id,
        s.store_id,
        s.quantity_on_hand,
        s.unit_cost,
        s.inventory_value,
        row_number() over (
            partition by s.product_id, s.store_id
            order by s.snapshot_date desc
        ) as row_num
    from snapshots as s

),

latest as (

    select
        r.snapshot_date,
        r.product_id,
        r.store_id,
        r.quantity_on_hand,
        r.unit_cost,
        r.inventory_value
    from ranked as r
    where r.row_num = 1

),

current_products as (

    select
        product_id,
        sku,
        product_name,
        category
    from {{ ref('dim_product') }}
    where is_current and product_id <> 'UNKNOWN'

),

stores as (

    select
        store_id,
        store_name,
        city,
        province
    from {{ ref('dim_store') }}
    where store_id <> 'UNKNOWN'

),

final as (

    select
        l.snapshot_date,
        l.product_id,
        cp.sku,
        cp.product_name,
        cp.category,
        l.store_id,
        st.store_name,
        st.city,
        st.province,
        l.quantity_on_hand,
        l.unit_cost,
        l.inventory_value,
        (l.quantity_on_hand <= 0) as is_out_of_stock,
        (l.quantity_on_hand <= 0) as needs_reorder
    from latest as l
    inner join current_products as cp
        on l.product_id = cp.product_id
    inner join stores as st
        on l.store_id = st.store_id

)

select * from final
