{% snapshot snap_products %}

{{
    config(
        target_schema='staging',
        unique_key='product_id',
        strategy='timestamp',
        updated_at='valid_from',
        tags=['snapshot']
    )
}}

select * from {{ ref('stg_products__versions') }}

{% endsnapshot %}
