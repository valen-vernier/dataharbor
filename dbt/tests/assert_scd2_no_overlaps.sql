with version_overlaps as (

    select
        'customer' as entity,
        a.customer_id as natural_key,
        a.valid_from as valid_from_a,
        a.valid_to as valid_to_a,
        b.valid_from as valid_from_b,
        b.valid_to as valid_to_b
    from {{ ref('dim_customer') }} as a
    inner join {{ ref('dim_customer') }} as b
        on a.customer_id = b.customer_id
        and a.customer_sk < b.customer_sk
    where
        a.customer_id <> 'UNKNOWN'
        and a.valid_from <= b.valid_to
        and b.valid_from <= a.valid_to

    union all

    select
        'product' as entity,
        a.product_id as natural_key,
        a.valid_from as valid_from_a,
        a.valid_to as valid_to_a,
        b.valid_from as valid_from_b,
        b.valid_to as valid_to_b
    from {{ ref('dim_product') }} as a
    inner join {{ ref('dim_product') }} as b
        on a.product_id = b.product_id
        and a.product_sk < b.product_sk
    where
        a.product_id <> 'UNKNOWN'
        and a.valid_from <= b.valid_to
        and b.valid_from <= a.valid_to

)

select * from version_overlaps
