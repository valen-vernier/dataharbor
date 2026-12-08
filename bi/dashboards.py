"""Spanish dashboard definitions for the DataHarbor Metabase instance."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CardDefinition:
    """One saved question rendered on a dashboard."""

    name: str
    description: str
    query: str
    display: str = "table"
    visualization_settings: dict[str, Any] = field(default_factory=dict)
    size_x: int = 12
    size_y: int = 6


@dataclass(frozen=True)
class DashboardDefinition:
    """A dashboard and the cards it contains."""

    name: str
    description: str
    cards: tuple[CardDefinition, ...]


def _graph(dimension: str, metric: str, x_title: str, y_title: str) -> dict[str, Any]:
    return {
        "graph.dimensions": [dimension],
        "graph.metrics": [metric],
        "graph.x_axis.title_text": x_title,
        "graph.y_axis.title_text": y_title,
    }


SALES = DashboardDefinition(
    name="Resumen de ventas",
    description="Evolución mensual, ticket promedio, sucursales y monedas.",
    cards=(
        CardDefinition(
            name="Evolución de ingresos",
            description="Ingresos netos por mes en pesos.",
            query="""
                select
                    month_start,
                    round(sum(revenue), 2) as ingresos
                from marts.mart_sales_monthly
                group by month_start
                order by month_start
            """,
            display="line",
            visualization_settings=_graph("month_start", "ingresos", "Mes", "Ingresos (ARS)"),
        ),
        CardDefinition(
            name="Ticket promedio mensual",
            description="Ingreso promedio por pedido y por mes.",
            query="""
                select
                    month_start,
                    round(sum(revenue) / nullif(sum(order_count), 0), 2) as ticket_promedio
                from marts.mart_sales_monthly
                group by month_start
                order by month_start
            """,
            display="line",
            visualization_settings=_graph(
                "month_start", "ticket_promedio", "Mes", "Ticket promedio (ARS)"
            ),
        ),
        CardDefinition(
            name="Ingresos por sucursal",
            description="Ingresos acumulados por sucursal.",
            query="""
                select
                    store_id,
                    round(sum(revenue), 2) as ingresos
                from marts.mart_sales_monthly
                group by store_id
                order by ingresos desc
            """,
            display="bar",
            visualization_settings=_graph("store_id", "ingresos", "Sucursal", "Ingresos (ARS)"),
        ),
        CardDefinition(
            name="Participación de monedas",
            description="Ventas denominadas en ARS y USD, expresadas en pesos.",
            query="""
                select
                    month_yyyymm,
                    round(sum(revenue_ars_denominated), 2) as ventas_ars,
                    round(sum(revenue_usd_denominated_ars), 2) as ventas_usd_en_ars,
                    round(sum(revenue_ars), 2) as total_ars,
                    round(
                        sum(revenue_usd_denominated_ars)
                        / nullif(sum(revenue_ars), 0),
                        4
                    ) as participacion_usd
                from marts.mart_sales_currency
                group by month_yyyymm
                order by month_yyyymm
            """,
            size_y=8,
        ),
    ),
)

PRODUCTS = DashboardDefinition(
    name="Rentabilidad de productos",
    description="Clasificación ABC, margen por producto y por categoría.",
    cards=(
        CardDefinition(
            name="Clasificación ABC",
            description="Cantidad de productos e ingresos por clase ABC.",
            query="""
                select
                    abc_class,
                    count(*) as productos,
                    round(sum(revenue), 2) as ingresos
                from marts.mart_product_abc
                group by abc_class
                order by abc_class
            """,
            display="bar",
            visualization_settings=_graph("abc_class", "ingresos", "Clase ABC", "Ingresos (ARS)"),
        ),
        CardDefinition(
            name="Productos con mayor margen",
            description="Top 10 de productos por margen acumulado.",
            query="""
                select
                    product_id,
                    product_name,
                    category,
                    round(sum(revenue), 2) as ingresos,
                    round(sum(margin), 2) as margen,
                    round(sum(margin) / nullif(sum(revenue), 0), 4) as margen_pct
                from marts.mart_product_margin
                group by product_id, product_name, category
                order by margen desc
                limit 10
            """,
            size_y=8,
        ),
        CardDefinition(
            name="Margen por categoría",
            description="Margen acumulado por categoría de producto.",
            query="""
                select
                    category,
                    round(sum(margin), 2) as margen,
                    round(sum(revenue), 2) as ingresos
                from marts.mart_product_margin
                group by category
                order by margen desc
            """,
            display="bar",
            visualization_settings=_graph("category", "margen", "Categoría", "Margen (ARS)"),
        ),
    ),
)

CUSTOMERS = DashboardDefinition(
    name="Segmentación de clientes",
    description="Segmentos RFM, valor por segmento y retención por cohorte.",
    cards=(
        CardDefinition(
            name="Clientes por segmento",
            description="Cantidad de clientes en cada segmento RFM.",
            query="""
                select
                    segment_label,
                    count(*) as clientes
                from marts.mart_customer_rfm
                group by segment_label
                order by clientes desc
            """,
            display="bar",
            visualization_settings=_graph("segment_label", "clientes", "Segmento", "Clientes"),
        ),
        CardDefinition(
            name="Valor por segmento",
            description="Gasto promedio y valor acumulado por segmento.",
            query="""
                select
                    segment_label,
                    count(*) as clientes,
                    round(avg(monetary), 2) as gasto_promedio,
                    round(sum(monetary), 2) as valor_total
                from marts.mart_customer_rfm
                group by segment_label
                order by valor_total desc
            """,
            size_y=8,
        ),
        CardDefinition(
            name="Retención por cohorte",
            description="Retención mensual de las cohortes de clientes.",
            query="""
                select
                    cohort_month,
                    cohort_size,
                    month_offset,
                    retained_customers,
                    retention_pct
                from marts.mart_cohort_retention
                where month_offset <= 6
                order by cohort_month, month_offset
            """,
            size_y=8,
        ),
    ),
)

INVENTORY = DashboardDefinition(
    name="Inventario",
    description="Valor por categoría, quiebres de stock e inventario por sucursal.",
    cards=(
        CardDefinition(
            name="Valor de inventario por categoría",
            description="Valor total del último snapshot por categoría.",
            query="""
                select
                    category,
                    sum(quantity_on_hand) as unidades,
                    round(sum(inventory_value), 2) as valor
                from marts.mart_inventory
                group by category
                order by valor desc
            """,
            display="bar",
            visualization_settings=_graph("category", "valor", "Categoría", "Valor (ARS)"),
        ),
        CardDefinition(
            name="Productos sin stock",
            description="Combinaciones producto-sucursal sin unidades disponibles.",
            query="""
                select
                    product_id,
                    product_name,
                    store_id,
                    store_name,
                    quantity_on_hand,
                    inventory_value
                from marts.mart_inventory
                where is_out_of_stock
                order by product_name, store_name
                limit 50
            """,
            size_y=8,
        ),
        CardDefinition(
            name="Inventario por sucursal",
            description="Unidades y valor del último snapshot por sucursal.",
            query="""
                select
                    store_id,
                    store_name,
                    sum(quantity_on_hand) as unidades,
                    round(sum(inventory_value), 2) as valor
                from marts.mart_inventory
                group by store_id, store_name
                order by valor desc
            """,
            size_y=8,
        ),
    ),
)

QUALITY = DashboardDefinition(
    name="Calidad de datos",
    description="Estado de los controles DQ, alertas, ejecuciones y rechazos.",
    cards=(
        CardDefinition(
            name="Estado de controles DQ",
            description="Último resultado registrado para cada control.",
            query="""
                select distinct on (check_name)
                    check_name,
                    status,
                    observed,
                    expected,
                    created_at
                from meta.dq_results
                order by check_name, created_at desc
            """,
            size_y=8,
        ),
        CardDefinition(
            name="Alertas DQ recientes",
            description="Advertencias y fallos de calidad más recientes.",
            query="""
                select
                    created_at,
                    check_name,
                    status,
                    observed,
                    expected
                from meta.dq_results
                where status <> 'pass'
                order by created_at desc
                limit 20
            """,
            size_y=8,
        ),
        CardDefinition(
            name="Últimas ejecuciones",
            description="Runs recientes de ingestión, dbt y calidad.",
            query="""
                select
                    run_id,
                    stage,
                    status,
                    rows_read,
                    rows_written,
                    rows_rejected,
                    duration_ms,
                    started_at,
                    finished_at
                from meta.pipeline_runs
                order by started_at desc
                limit 20
            """,
            size_y=8,
        ),
        CardDefinition(
            name="Rechazos por motivo",
            description="Filas rechazadas agrupadas por motivo.",
            query="""
                select
                    reason,
                    count(*) as rechazos
                from meta.rejected_rows
                group by reason
                order by rechazos desc
            """,
            display="bar",
            visualization_settings=_graph("reason", "rechazos", "Motivo", "Rechazos"),
        ),
    ),
)

DASHBOARDS = (SALES, PRODUCTS, CUSTOMERS, INVENTORY, QUALITY)

__all__ = [
    "DASHBOARDS",
    "CardDefinition",
    "DashboardDefinition",
]
