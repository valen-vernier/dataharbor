{% snapshot snap_customers %}

{{
    config(
        target_schema='staging',
        unique_key='customer_id',
        strategy='timestamp',
        updated_at='valid_from',
        tags=['snapshot']
    )
}}

select * from {{ ref('stg_files__customers') }}

{% endsnapshot %}
