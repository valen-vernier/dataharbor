with dates as (

    select generate_series(
        '{{ var("date_start") }}'::date,
        '{{ var("date_end") }}'::date,
        interval '1 day'
    )::date as full_date

),

holidays as (

    select holiday_date
    from {{ ref('stg_seed__holidays') }}

)

select
    to_char(d.full_date, 'YYYYMMDD')::integer as date_sk,
    d.full_date,
    extract(year from d.full_date)::integer as year,
    extract(quarter from d.full_date)::integer as quarter,
    extract(month from d.full_date)::integer as month,
    case extract(month from d.full_date)
        when 1 then 'Enero'
        when 2 then 'Febrero'
        when 3 then 'Marzo'
        when 4 then 'Abril'
        when 5 then 'Mayo'
        when 6 then 'Junio'
        when 7 then 'Julio'
        when 8 then 'Agosto'
        when 9 then 'Septiembre'
        when 10 then 'Octubre'
        when 11 then 'Noviembre'
        when 12 then 'Diciembre'
    end as month_name,
    to_char(d.full_date, 'YYYY-MM') as month_yyyymm,
    extract(week from d.full_date)::integer as week_of_year,
    extract(day from d.full_date)::integer as day_of_month,
    extract(isodow from d.full_date)::integer as day_of_week,
    case extract(isodow from d.full_date)
        when 1 then 'Lunes'
        when 2 then 'Martes'
        when 3 then 'Miércoles'
        when 4 then 'Jueves'
        when 5 then 'Viernes'
        when 6 then 'Sábado'
        when 7 then 'Domingo'
    end as day_name,
    extract(isodow from d.full_date) in (6, 7) as is_weekend,
    (h.holiday_date is not null) as is_holiday_ar
from dates as d
left join holidays as h
    on d.full_date = h.holiday_date
