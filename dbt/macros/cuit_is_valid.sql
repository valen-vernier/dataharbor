{% macro cuit_is_valid(column) %}
    case
        when {{ column }} is null or length({{ column }}) <> 11 then false
        else
            (
                case
                    when 11 - mod(
                        (substr({{ column }}, 1, 1)::int * 5)
                        + (substr({{ column }}, 2, 1)::int * 4)
                        + (substr({{ column }}, 3, 1)::int * 3)
                        + (substr({{ column }}, 4, 1)::int * 2)
                        + (substr({{ column }}, 5, 1)::int * 7)
                        + (substr({{ column }}, 6, 1)::int * 6)
                        + (substr({{ column }}, 7, 1)::int * 5)
                        + (substr({{ column }}, 8, 1)::int * 4)
                        + (substr({{ column }}, 9, 1)::int * 3)
                        + (substr({{ column }}, 10, 1)::int * 2),
                        11
                    ) = 11 then 0
                    when 11 - mod(
                        (substr({{ column }}, 1, 1)::int * 5)
                        + (substr({{ column }}, 2, 1)::int * 4)
                        + (substr({{ column }}, 3, 1)::int * 3)
                        + (substr({{ column }}, 4, 1)::int * 2)
                        + (substr({{ column }}, 5, 1)::int * 7)
                        + (substr({{ column }}, 6, 1)::int * 6)
                        + (substr({{ column }}, 7, 1)::int * 5)
                        + (substr({{ column }}, 8, 1)::int * 4)
                        + (substr({{ column }}, 9, 1)::int * 3)
                        + (substr({{ column }}, 10, 1)::int * 2),
                        11
                    ) = 10 then 9
                    else 11 - mod(
                        (substr({{ column }}, 1, 1)::int * 5)
                        + (substr({{ column }}, 2, 1)::int * 4)
                        + (substr({{ column }}, 3, 1)::int * 3)
                        + (substr({{ column }}, 4, 1)::int * 2)
                        + (substr({{ column }}, 5, 1)::int * 7)
                        + (substr({{ column }}, 6, 1)::int * 6)
                        + (substr({{ column }}, 7, 1)::int * 5)
                        + (substr({{ column }}, 8, 1)::int * 4)
                        + (substr({{ column }}, 9, 1)::int * 3)
                        + (substr({{ column }}, 10, 1)::int * 2),
                        11
                    )
                end
            ) = substr({{ column }}, 11, 1)::int
    end
{% endmacro %}
