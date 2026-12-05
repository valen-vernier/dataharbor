{% macro surrogate_key_int(columns) -%}
    (
        ('x' || substr(md5(
            {%- for column in columns -%}
                {{ column }}::text{% if not loop.last %} || '|' || {% endif %}
            {%- endfor -%}
        ), 1, 15))::bit(60)::bigint
    )
{%- endmacro %}
